"""Bounded PDFium/OCR workers and the selected minimum preprocessing rules."""

import argparse
from collections import Counter, defaultdict
import csv
import gc
import json
import logging
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import unicodedata

from modules.pdf_support import pdfium_links, render_page, validate_file, validate_pages


VERSION = "minimum-v1"
LIMITS = {"max_file_bytes": 10 * 1024 * 1024, "max_pages": 30, "max_render_pixels": 12_000_000}
MAX_PAGE_CHARS=100_000
MAX_DOCUMENT_CHARS=300_000
MAX_OUTPUT_BYTES=8*1024*1024
MAX_WORKER_RSS=768*1024*1024
# Only these fixed reason strings leave the worker; other messages could carry document content.
WORKER_REASONS={"encrypted_pdf","page_limit","no_pages","file_size_limit","invalid_magic_bytes",
                "geometry_text_limit","extracted_text_limit","ocr_text_limit","ocr_output_limit"}
BULLET = re.compile(r"^\s*(?:[-*•●▪▶]|\d+[.)])\s*")


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize(raw):
    text = unicodedata.normalize("NFC", raw).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def key(text):
    return " ".join(normalize(text).split())


def korean(c):
    return "\uac00" <= c <= "\ud7a3" or "\u1100" <= c <= "\u11ff" or "\u3130" <= c <= "\u318f"


def metrics(raw):
    visible = [c for c in raw if not c.isspace()]
    return {"chars": len(visible), "korean_ratio": sum(korean(c) for c in visible) / max(len(visible), 1),
            "replacement_ratio": raw.count("\ufffd") / max(len(visible), 1),
            "control_ratio": sum(unicodedata.category(c) == "Cc" and c not in "\n\r\t" for c in raw) / max(len(raw), 1)}


def bad_quality(m):
    return m["replacement_ratio"] >= .01 or m["control_ratio"] >= .01


def needs_ocr(raw):
    m = metrics(raw)
    return m["chars"] < 100 or bad_quality(m)


def select_path(pdf, ocr):
    before = metrics(pdf)
    if ocr is None:
        return "text", "PDF 텍스트 사용; OCR 미실행 또는 실패"
    after = metrics(ocr)
    if after["chars"] and not bad_quality(after):
        if bad_quality(before) and (after["replacement_ratio"] + after["control_ratio"] <
                                    before["replacement_ratio"] + before["control_ratio"]):
            return "ocr", "원문 깨짐 지표가 낮아진 OCR 150 선택"
        if before["chars"] < 100 and after["chars"] >= before["chars"] + 20:
            return "ocr", "텍스트 부족 페이지에서 OCR 150으로 텍스트 회복"
    return "text", "OCR의 명확한 회복 신호가 없어 PDF 텍스트 유지"


def native_geometry(page, textpage):
    lines = [];total=0
    count = textpage.count_rects()
    for index in range(min(count, 1500)):
        left, bottom, right, top = textpage.get_rect(index)
        text = textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top).strip()
        total+=len(text)
        if total>MAX_DOCUMENT_CHARS:raise ValueError("geometry_text_limit")
        if text and "\n" not in text and "\r" not in text:
            lines.append({"text": text, "bbox": [left, page.get_height()-top, right, page.get_height()-bottom],
                          "paragraph": None})
    return lines


def tsv_lines(path):
    if path.stat().st_size>MAX_OUTPUT_BYTES:raise ValueError("ocr_output_limit")
    grouped = defaultdict(list)
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row.get("text", "").strip():
                grouped[(row["block_num"], row["par_num"], row["line_num"])].append(row)
    lines = []
    for (block, paragraph, _), rows in grouped.items():
        x = min(int(r["left"]) for r in rows); y = min(int(r["top"]) for r in rows)
        right = max(int(r["left"])+int(r["width"]) for r in rows)
        bottom = max(int(r["top"])+int(r["height"]) for r in rows)
        lines.append({"text": " ".join(r["text"] for r in rows), "bbox": [x,y,right,bottom],
                      "paragraph": f"{block}:{paragraph}"})
    return lines


def worker_limits():
    if sys.platform.startswith("linux"):
        import resource
        # Child only: reserve memory for FastAPI, DB and LLM clients on 4GB hosts.
        resource.setrlimit(resource.RLIMIT_AS,(1536*1024**2,1536*1024**2))
        resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024**2,64*1024**2))


def worker(job):
    import pypdfium2 as pdfium
    source = Path(job["input"]); folder = Path(job["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    validate_file(source, LIMITS)
    result = {"status": "ok", "pages": []}
    with pdfium.PdfDocument(source) as pdf:
        if pdfium.raw.FPDF_GetSecurityHandlerRevision(pdf.raw) >= 0:
            raise ValueError("encrypted_pdf")
        validate_pages(len(pdf), LIMITS)
        result["page_count"] = len(pdf)
        indices = range(len(pdf)) if job["operation"] == "parse" else [job["page"]-1]
        total=0
        for index in indices:
            number = index+1
            if job["operation"] == "parse":
                page = pdf[index]; tp = None
                try:
                    tp = page.get_textpage()
                    count=tp.count_chars()
                    total+=count
                    if count>MAX_PAGE_CHARS or total>MAX_DOCUMENT_CHARS:raise ValueError("extracted_text_limit")
                    raw = tp.get_text_bounded()
                    (folder/f"page_{number:03d}.pdfium.txt").write_text(raw, encoding="utf-8")
                    row = {"page": number, "height": page.get_height(),
                           "geometry": native_geometry(page,tp), "links": pdfium_links(pdf,page,tp)}
                finally:
                    if tp: tp.close()
                    page.close()
            else:
                image = render_page(pdf,number,150,LIMITS)
                raster = folder/f"page_{number:03d}.ocr_input.png"
                try: image.save(raster,"PNG"); height=image.height
                finally: image.close()
                prefix = folder/f"page_{number:03d}.ocr150"
                try:
                    subprocess.run(["tesseract",str(raster),str(prefix),"-l","kor+eng","--dpi","150",
                                    "--psm","3","txt","tsv"],check=True,timeout=60,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   env=dict(os.environ,OMP_THREAD_LIMIT="2"))
                finally: raster.unlink(missing_ok=True)
                textfile=Path(str(prefix)+".txt")
                if textfile.stat().st_size>MAX_PAGE_CHARS*4:raise ValueError("ocr_text_limit")
                geometry=tsv_lines(Path(str(prefix)+".tsv"))
                row={"page":number,"geometry":geometry,"height":height}
            result["pages"].append(row)
            gc.collect()
    return result


def isolated(job, root, timeout):
    import psutil
    tag = f"{job['id']}_{job['operation']}_{job.get('page',0)}"
    jobfile=root/"jobs"/(tag+".json"); outfile=root/"jobs"/(tag+".result.json")
    dump(jobfile,job)
    outfile.unlink(missing_ok=True)
    started=time.perf_counter()
    process=subprocess.Popen([sys.executable,"-m","modules.portfolio_preprocessing","--worker",
                              "--job",str(jobfile),"--result",str(outfile)],
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    peak=0; monitor=psutil.Process(process.pid); stopped=None
    while process.poll() is None:
        try: peak=max(peak,sum(p.memory_info().rss for p in [monitor]+monitor.children(recursive=True)))
        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
        if peak>MAX_WORKER_RSS or time.perf_counter()-started>timeout:
            stopped="memory_limit" if peak>MAX_WORKER_RSS else "timeout"
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            break
        time.sleep(.1)
    process.wait()
    if outfile.exists() and outfile.stat().st_size<=MAX_OUTPUT_BYTES:
        try:data=json.loads(outfile.read_text())
        except (ValueError,OSError):data={"status":"invalid_worker_output"}
    else:data={"status":"worker_exit"}
    if stopped:data["status"]=stopped
    elif process.returncode!=0:data["status"]="worker_exit"
    data.update(seconds=time.perf_counter()-started,peak_rss_mib=peak/1024**2,exit_code=process.returncode)
    dump(outfile,data)
    return data


def margin_candidates(geometry,height):
    return {(zone,key(line["text"])) for line in geometry
            for zone in (["header"] if line["bbox"][3] < height*.07 else
                         ["footer"] if line["bbox"][1] > height*.93 else []) if key(line["text"])}


def utility_margin(text):
    # Only unambiguous utility material; repeated project/technology headings stay.
    if re.search(r"프로젝트|project|경험|experience|역할|기여|성과|설계|기술|skill",text,re.I):return False
    return bool(re.fullmatch(r"(?:page\s*)?\d+(?:\s*[/|-]\s*\d+)?",text,re.I) or
                re.fullmatch(r"(?:my\s+)?portfolio",text,re.I) or
                re.search(r"copyright|all rights reserved|©|^https?://|^[^\s@]+@[^\s@]+\.[^\s@]+$",text,re.I))


def margin_signature(zone,text):
    if re.fullmatch(r"(?:page\s*)?\d{1,2}(?:\s*[/|-]\s*\d{1,2})?",text,re.I):
        return zone,"<PAGE_NUMBER>"
    return zone,text


def clean_page(normalized,geometry,remove):
    indexed=defaultdict(list)
    for line in geometry:indexed[key(line["text"])].append(line)
    occurrences=Counter(key(line) for line in normalized.splitlines())
    parts=[]; previous=None
    for rawline in normalized.splitlines(keepends=True):
        text=rawline.rstrip("\n"); token=key(text)
        # A repeated utility string can also occur in the body. With no glyph
        # offsets, retain every ambiguous occurrence rather than deleting it.
        if token in remove and occurrences[token]==1 and len(indexed.get(token,[]))==1:
            previous=None; continue
        matches=indexed.get(token,[])
        geo=matches[0] if len(matches)==1 else None
        join=False
        if text and parts and previous and geo and not BULLET.match(text) and not BULLET.match(previous["text"]):
            old=previous["geo"]
            if old and len(previous["text"])>=40 and not re.search(r"[.!?。:;]$",previous["text"].rstrip()):
                a=old["bbox"]; b=geo["bbox"]; h=max(1,a[3]-a[1]); nh=max(1,b[3]-b[1])
                same_shape=abs(a[0]-b[0])<h*.5 and 0<=b[1]-a[3]<h and abs(nh/h-1)<.25
                same_paragraph=old.get("paragraph") is not None and old["paragraph"]==geo.get("paragraph")
                english_continuation=bool(re.match(r"^[a-z]",text) and re.search(r"[A-Za-z]$",previous["text"]))
                join=same_shape and (same_paragraph or english_continuation)
        if join:
            parts[-1]=parts[-1].rstrip("\n")+" "+text+ ("\n" if rawline.endswith("\n") else "")
        else:parts.append(rawline)
        previous={"text":text,"geo":geo} if text else None
    return "".join(parts).strip()


def units(text):
    return [4 if korean(c) else 1 for c in text]


def estimate(text):
    return math.ceil(sum(units(text))/4)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    args=parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        worker_limits()
        data=worker(json.loads(args.job.read_text()))
    except Exception as error:
        reason=str(error) if str(error) in WORKER_REASONS else "unknown"
        data={"status":"error","error_type":type(error).__name__,"reason":reason}
    dump(args.result,data)
