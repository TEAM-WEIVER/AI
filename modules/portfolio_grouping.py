"""Document-local rules. Never import evaluation labels or candidate-specific names."""

from collections import Counter
from difflib import SequenceMatcher
import math
import re
import statistics
import unicodedata
from urllib.parse import urlsplit


VERSION = "project-rules-v3"
STOP = set("api aws ai llm ui ux fe be frontend backend spring springboot java javascript typescript python react vue redis mysql postgresql docker kubernetes github git http https jwt websocket rabbitmq client server cache data sql ocr problem analyze action result case project intro about me role period status service system architecture 주요 문제 해결 구현 결과 수행 내용 프로젝트 서비스 시스템 기술 사용 개발 설계 처리 기능 통해 위해 대한 기반 관리 구성 경우 있도록 합니다 했습니다 있습니다".split())
GENERIC = re.compile(r"^(?:intro\b|about\s*me\b|ai\s*workflow\b|주요\s*문제\s*해결|수행\s*내용|문제\s*상황|요구\s*사항|구현\b|해결\s*방향|주요\s*성과|기술\s*스택|시스템\s*아키텍처|컴포넌트|프로젝트\s*개요|규모\b|수상\b|장학\b)", re.I)
PROFILE = re.compile(r"^(?:intro\b|about\s*me\b|ai\s*workflow\b|프로필|자기소개|이력서)", re.I)
MARKERS = ("프로젝트개요", "기술스택", "주요업무", "작업기간", "구성원", "소속", "역할", "규모", "시스템아키텍처", "서비스배경", "서비스목적", "role", "period")
NUMBER = re.compile(r"(?:project|프로젝트)\s*[-:#：]?\s*(\d{1,2})(?!\d)", re.I)


def key(text):
    return re.sub(r"[^a-z0-9가-힣]", "", unicodedata.normalize("NFKC", text).lower())


def title_root(text):
    text = NUMBER.sub("", text)
    text = re.sub(r"\(?\s*v\.?\s*\d+(?:\.\d+)+\s*\)?", "", text, flags=re.I)
    text = re.split(r"\s+[-–—|]\s+", text)[0]
    text = re.sub(r"^([A-Za-z][A-Za-z0-9 -]+?)\s*의\s+.*$", r"\1", text)
    return text.strip(" -–—|:：·()")


def layout_lines(page):
    """Recombine same-baseline rectangle fragments for heading signals only."""
    merged=[]
    for row in sorted(page.get("geometry", []), key=lambda r:(r["bbox"][1],r["bbox"][0])):
        x1,y1,x2,y2=row["bbox"];h=y2-y1
        if h<=0:continue
        target=None
        for line in reversed(merged):
            a,b,c,d=line["bbox"];old_h=d-b
            if y1-d>h*2:break
            overlap=max(0,min(d,y2)-max(b,y1))
            if overlap/min(h,old_h) >= .65 and .45<=h/old_h<=2.2 and 0<=x1-c<max(h,old_h)*3:
                target=line;break
        if target:
            target["text"]+=" "+row["text"]
            a,b,c,d=target["bbox"];target["bbox"]=[a,min(b,y1),x2,max(d,y2)]
        else:merged.append({"text":row["text"],"bbox":list(row["bbox"])})
    return merged


def heading_candidates(page, height, ignored_headers=()):
    lines = []
    for row in layout_lines(page):
        text = row["text"].strip()
        x1, y1, x2, y2 = row["bbox"]
        if text and len(text) <= 110 and 0 <= y1 < height * .21 and y2 > y1 and not (y1<height*.07 and key(text) in ignored_headers):
            lines.append({"text": text, "relative_height": (y2-y1)/height, "y": y1/height})
    # Text extraction order alone is not layout order; use the highest band,
    # then prefer prominent lines within that band. Keep all for diagnostics.
    if lines:
        earliest = min(x["y"] for x in lines)
        first_band = [x for x in lines if x["y"] <= earliest + .065]
        first_band.sort(key=lambda x: (-x["relative_height"], x["y"]))
        return first_band + sorted([x for x in lines if x not in first_band], key=lambda x: x["y"])
    return [{"text": t, "relative_height": 0, "y": None}
            for t in page["cleaned"].splitlines()[:8] if t.strip()][:3]


def build_features(document):
    rows = []
    frequency = Counter()
    heights_by_page={p["page"]:p["height"] for p in document["pages"]}
    header_counts=Counter()
    for p in document["pages"]:
        height=heights_by_page[p["page"]]
        header_counts.update({key(g["text"]) for g in layout_lines(p) if g["bbox"][1]<height*.07 and (g["bbox"][3]-g["bbox"][1])/height<.013})
    ignored_headers={k for k,n in header_counts.items() if n>=max(2,math.ceil(len(document["pages"])*.6))}
    for page in document["pages"]:
        height = heights_by_page[page["page"]]
        candidates = heading_candidates(page, height, ignored_headers)
        first = candidates[0]["text"] if candidates else ""
        root = title_root(first)
        compact = key(page["cleaned"])
        marker_hits = [m for m in MARKERS if key(m) in compact]
        tag_match = NUMBER.search("\n".join(c["text"] for c in candidates))
        heights = [(g["bbox"][3]-g["bbox"][1])/height for g in page.get("geometry", [])
                   if g["bbox"][3] > g["bbox"][1]]
        prominence = candidates[0]["relative_height"] / statistics.median(heights) if candidates and heights else 0
        top = "\n".join(c["text"] for c in candidates)
        # Candidate proper-name roots are gathered only from top layout bands,
        # including a small CASE heading above a larger technical title.
        terms = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", top)
                 if w.lower() not in STOP and len(w) >= 4}
        frequency.update(terms)
        cases = bool(re.search(r"\bcase\s*\d", page["cleaned"], re.I))
        profile_signal = bool(PROFILE.search(root))
        mixed_profile = bool(re.search(r"about\s*me", page["cleaned"], re.I) and cases)
        mixed_workflow = bool(cases and re.search(r"agentic|검토[·ㆍ/\s-]*승인|개발\s*절차", page["cleaned"], re.I))
        generic = bool(GENERIC.search(root))
        short_name=bool(len(root)<=55 and (len(re.findall(r"[가-힣]",root))>=4 or re.fullmatch(r"[A-Z][A-Za-z0-9-]{4,}",root) and root.lower() not in STOP))
        cover = (not generic and ((len(marker_hits) >= 3) or (len(marker_hits) >= 2 and prominence >= 1.35)
                                 or (len(marker_hits)>=1 and prominence>=2.5 and short_name)))
        # A profile widget inside a project screenshot is not the document's
        # profile page. Cover signals override that weak title-only signal.
        profile_fields=sum(k in compact for k in ("학력","경력","수상","관심직무","주요기술","education","aboutme","communication"))
        awards_page="수상" in compact and "장학" in compact and len(marker_hits)<2
        profile_signal=profile_signal or (page["page"]==1 and profile_fields>=2) or awards_page
        repos = set(); invalid_links=0
        for url in page.get("links", []):
            try:
                parsed = urlsplit(url)
                parts = parsed.path.strip("/").split("/")
                if parsed.hostname == "github.com" and len(parts) >= 2:
                    repos.add("/".join(parts[:2]).removesuffix(".git").lower())
            except (ValueError,TypeError,AttributeError):
                invalid_links+=1
        rows.append({"page": page["page"], "title": first, "title_root": root,
                     "title_key": key(root), "headings": candidates,
                     "prominence": round(prominence, 3), "cover_markers": marker_hits,
                     "cover": cover, "number_tag": tag_match.group(1) if tag_match else None,
                     "profile": profile_signal and not mixed_profile and not cover,
                     "mixed": mixed_profile or mixed_workflow,
                     "generic_heading": generic, "top_terms": terms,
                     "repos": sorted(repos), "invalid_links":invalid_links,
                     "text": page["cleaned"]})
    recurring = {t for t,n in frequency.items() if n >= 2}
    for row in rows:
        row["recurring_names"] = sorted(row["top_terms"] & recurring)
    return rows


MAX_CARRY_PAGES = 6


def comparable(a, b):
    if any(v and v.startswith(("number:","segment-")) for v in (a,b)):
        return a == b
    return bool(a and b and (a == b or (min(len(a),len(b)) >= 5 and SequenceMatcher(None,a,b).ratio() >= .86)))


def group_pages(features):
    assignments = []; groups = []; current = None; last_anchor = None
    # Only within-document title recurrence is used; no human project names.
    repeats = Counter(r["title_key"] for r in features if not r["generic_heading"] and not r["profile"])
    for row in features:
        warnings = []
        if row.get("invalid_links"):warnings.append("비정상 링크: 프로젝트 식별 신호에서 제외")
        if row["mixed"]: warnings.append("프로젝트와 소개/개발 방식이 혼재: 페이지 전체 귀속 금지, 문장 범위 검토 필요")
        if row["profile"]:
            assignments.append({"page":row["page"],"group":None,"kind":"shared_context","reason":"소개/일반 작업 방식 제목: 프로젝트에 귀속하지 않음","warnings":warnings})
            current = None; last_anchor = None
            continue
        anchor = None; strength = None; reason = ""
        if row["number_tag"]:
            anchor = "number:"+row["number_tag"]; strength = "number"
            reason = "상단의 명시적인 프로젝트 번호"
        elif row["cover"]:
            anchor = row["title_key"]; strength = "cover"
            reason = "프로젝트 표지: 개요·역할·기간 등 복수 표지 항목"
        elif not row["generic_heading"] and repeats[row["title_key"]] >= 2:
            anchor = row["title_key"]; strength = "repeated_title"
            reason = "문서 안에서 반복되는 프로젝트 제목 접두부"
        elif len(row["recurring_names"]) == 1:
            anchor = key(row["recurring_names"][0]); strength = "recurring_name"
            reason = "문서 상단에서 반복되는 고유명 후보 (기술명 제외 휴리스틱)"
        elif row["mixed"]:
            known = {n for f in features for n in f["recurring_names"]}
            hits = [n for n in known if re.search(r"(?<![a-z])"+re.escape(n)+r"(?![a-z])", row["text"], re.I)]
            if len(hits) == 1:
                anchor = key(hits[0]); strength = "mixed_named"
                reason = "소개와 CASE가 혼재한 페이지의 반복 프로젝트명 후보: 주 프로젝트만 임시 연결"
        if anchor is None and current is not None:
            distance = row["page"] - last_anchor if last_anchor is not None else 999
            if distance <= MAX_CARRY_PAGES:
                reason = f"새 프로젝트 표지/번호 없음: 앞 프로젝트 문맥 계승 ({distance}장)"
                warnings.append("계승 추정: 이 페이지에서 독립 프로젝트 식별 근거 미확인")
            else:
                current = None
                reason = "프로젝트 식별 신호 없이 계승 상한 초과: 미확정"
        elif anchor is None:
            reason = "프로젝트 식별 신호 없음: 미확정"
        if anchor:
            same = current is not None and comparable(groups[current]["identity"], anchor)
            if same and row["cover"] and row.get("repos") and groups[current].get("repositories") and not set(row["repos"]) & set(groups[current]["repositories"]):
                same=False
                reason+="; 같은 이름이지만 새 표지의 저장소 식별자가 달라 분리"
            if not same:
                current = len(groups)
                groups.append({"id":f"g{current+1:02d}","identity":anchor,"title":row["title_root"],"pages":[],"anchor_strength":strength,"repositories":row.get("repos",[])})
            last_anchor = row["page"]
        gid = groups[current]["id"] if current is not None else None
        if gid: groups[current]["pages"].append(row["page"])
        assignments.append({"page":row["page"],"group":gid,"kind":"mixed_review" if row["mixed"] else ("project_candidate" if gid else "unresolved"),"reason":reason,"warnings":warnings})
    return {"groups":groups,"assignments":assignments}
