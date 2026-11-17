"""Production page extraction with the benchmarked PDFium/OCR 150 rules."""

from collections import Counter
import hashlib
import math
from pathlib import Path
import tempfile
import threading
import time

from modules.portfolio import PortfolioProcessingError, download_portfolio_pdf, download_s3_portfolio_pdf
from modules.portfolio_preprocessing import (
    LIMITS, bad_quality, clean_page, isolated, margin_candidates, margin_signature,
    metrics, needs_ocr, normalize, select_path, utility_margin,
)


MAX_TEXT_CHARS=100_000
# Worker rejection reasons that map to a portfolio_issue; anything else is "unreadable".
WORKER_REASON_ISSUES={"encrypted_pdf":"encrypted","page_limit":"too_many_pages",
                      "extracted_text_limit":"text_too_long","geometry_text_limit":"text_too_long",
                      "ocr_text_limit":"text_too_long"}
DOCUMENT_OCR_BUDGET_SECONDS=300
_pdf_slot=threading.BoundedSemaphore(1)


def pages_text(pages):
    return "\n\n".join(f'<page n="{p["page"]}">\n{p["cleaned"]}\n</page>' for p in pages)


def extract_portfolio_document(file_key):
    return extract_pdf_document(download_portfolio_pdf(file_key))


def extract_s3_portfolio_document(bucket, key, version_id=None):
    return extract_pdf_document(download_s3_portfolio_pdf(bucket, key, version_id))


def extract_pdf_document(content):
    if not content or len(content)>LIMITS["max_file_bytes"] or not content.startswith(b"%PDF"):
        raise PortfolioProcessingError("Invalid portfolio PDF or file size limit.")
    with _pdf_slot, tempfile.TemporaryDirectory(prefix="weiver-pdf-") as tmp:
        root=Path(tmp);source=root/"source.pdf";folder=root/"pages"
        source.write_bytes(content)
        job={"id":"portfolio","input":str(source),"folder":str(folder),"operation":"parse"}
        parsed=isolated(job,root,60)
        if parsed["status"]!="ok":
            raise PortfolioProcessingError("PDFium parsing failed, timed out, or rejected the PDF.",
                                           WORKER_REASON_ISSUES.get(parsed.get("reason"),"unreadable"))
        pages=[];total=0;deadline=time.monotonic()+DOCUMENT_OCR_BUDGET_SECONDS
        for row in parsed["pages"]:
            number=row["page"];stem=f"page_{number:03d}"
            raw=(folder/(stem+".pdfium.txt")).read_text(encoding="utf-8")
            ocr=None;ocr_run=None;geometry=row["geometry"]
            if needs_ocr(raw):
                remaining=deadline-time.monotonic()
                ocr_run=isolated(dict(job,operation="ocr",page=number),root,min(75,remaining)) if remaining>0 else {"status":"document_budget"}
                if ocr_run["status"]=="ok":
                    ocr=(folder/(stem+".ocr150.txt")).read_text(encoding="utf-8")
            selected,_=select_path(raw,ocr)
            chosen=ocr if selected=="ocr" else raw
            if selected=="ocr":geometry=ocr_run["pages"][0]["geometry"]
            height=ocr_run["pages"][0]["height"] if selected=="ocr" else row["height"]
            text=normalize(chosen);total+=len(raw)+len(ocr or "")
            if total>MAX_TEXT_CHARS*3:
                raise PortfolioProcessingError("Portfolio extracted text exceeds the character limit.","text_too_long")
            if not text and ocr_run and ocr_run["status"]!="ok":
                raise PortfolioProcessingError("OCR is required but unavailable, failed, or timed out.")
            warnings=[]
            if bad_quality(metrics(chosen)):warnings.append("selected_text_quality")
            if ocr_run and ocr_run["status"]!="ok":warnings.append("ocr_failed")
            pages.append({"page":number,"selected":selected,"normalized":text,"geometry":geometry,"height":height,
                          "margins":list(margin_candidates(geometry,height)),"links":row["links"],
                          "warnings":warnings})
        repeated=Counter()
        for page in pages:repeated.update(set(margin_signature(*x) for x in page["margins"]))
        confirmed={s for s,n in repeated.items() if n>=max(3,math.ceil(len(pages)*.6))}
        for page in pages:
            remove={text for zone,text in page["margins"] if margin_signature(zone,text) in confirmed and utility_margin(text)}
            cleaned=clean_page(page.pop("normalized"),page["geometry"],remove)
            page.pop("margins")
            if metrics(cleaned)["chars"]<100:page["warnings"].append("low_text")
            page["cleaned"]=cleaned
        full=pages_text(pages)
        if not any(p["cleaned"].strip() for p in pages):
            raise PortfolioProcessingError("Portfolio contains no usable text after OCR.","no_text")
        if len(full)>MAX_TEXT_CHARS:
            raise PortfolioProcessingError("Portfolio text exceeds the character limit.","text_too_long")
        return {"status":"ok","sha256":hashlib.sha256(content).hexdigest(),"pages":pages,
                "parse":{k:v for k,v in parsed.items() if k!="pages"},
                "full_text":full,"source_kind":"pdf","warnings":[]}


def document_from_text(text, source_kind="profile"):
    """One logical page for a profile without a PDF."""
    if len(text)>MAX_TEXT_CHARS:raise PortfolioProcessingError("Portfolio text exceeds the character limit.","text_too_long")
    pages=[{"page":1,"cleaned":normalize(text),"selected":"text","geometry":[],"height":1000,
            "links":[],"warnings":[]}]
    return {"status":"ok","sha256":hashlib.sha256(text.encode()).hexdigest(),"pages":pages,
            "full_text":pages_text(pages),
            "source_kind":source_kind,"warnings":["layout_unavailable"]}
