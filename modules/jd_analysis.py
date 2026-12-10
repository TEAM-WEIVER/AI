"""Structure a pasted job posting (WEI-16 contract ①) with one LLM call grounded by unit ids.

The posting is split into numbered units. The model only points at unit ids, so every
requirement's `quote` is verbatim source text, and ids the model invents are dropped.
"""
import json
import re

from modules.normalize import lookup_skill, skill_key, skill_keys, split_skill_names

MAX_UNITS = 400
MAX_CHARS = 30_000
LONG_LINE = 100

KINDS = ("REQUIRED", "PREFERRED")
LEVELS = ("REQUIRED", "PREFERRED", "MENTIONED")
LEVEL_RANK = {level: i for i, level in enumerate(LEVELS)}
JOBS = ("DEVELOPER", "PLANNING", "DESIGN", "DATA", "OTHER")
DEVELOPER_ROLES = ("BACKEND", "FRONTEND", "FULLSTACK", "MOBILE", "AI_ML", "DATA_ENGINEERING",
    "DEVOPS_INFRA", "EMBEDDED", "GAME", "QA", "SECURITY", "OTHER_DEV")
EXPERIENCE_TYPES = ("ENTRY", "EXPERIENCED", "ANY", "UNKNOWN")

_INVISIBLE = re.compile(r"[​‌‍⁠﻿]")
_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|(?<=요\.)|(?<=다\.)")
_BULLET = re.compile(r"^[\s\-–·•*▪●◦ㆍ■□▶►✔✅☑︎]+")


class JdAnalysisError(RuntimeError):
    """The provider call failed or returned nothing usable. Message carries no posting text."""


def split_lines(text):
    """Split text into lines: tab-joined cells separated, long prose split further into sentences."""
    text = _INVISIBLE.sub("", text or "").replace("\u00a0", " ").replace("\r", "\n")
    units = []
    for raw in text.replace("\t", "\n").split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            continue
        parts = [p.strip() for p in _SENTENCE_END.split(line)] if len(line) > LONG_LINE else [line]
        units.extend(p for p in parts if p)
    return units


def segment(description):
    """Split pasted text into capped, numbered units."""
    units = split_lines(description)
    total, kept = 0, []
    for unit in units[:MAX_UNITS]:
        total += len(unit)
        if total > MAX_CHARS:
            break
        kept.append(unit)
    return [{"id": f"u{i}", "text": t} for i, t in enumerate(kept, 1)]


def display_text(unit_text, limit=60):
    text = _BULLET.sub("", unit_text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _insufficient():
    return {"jd_status": "INSUFFICIENT", "job": None, "role": None, "experience_level": None,
        "responsibilities": [], "requirements": [], "tech_stack": [], "culture_signals": []}


def _ids(value, known):
    out = []
    for item in value if isinstance(value, list) else []:
        uid = str(item).strip()
        if uid in known and uid not in out:
            out.append(uid)
    return out


_HANGUL = re.compile(r"[가-힣]")
_PAREN = re.compile(r"[(（]([^()（）]*)[)）]")
_PREFERRED_WORDS = ("우대", "있으면 좋", "nice to have", "preferred")


def _clean_skill(name):
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    return name if 0 < len(name) <= 40 else None


def _preferred_asides(text):
    return [g for g in _PAREN.findall(text) if any(w in g.lower() for w in _PREFERRED_WORDS)]


def _aside_keys(required_quotes):
    """Comparison text of "(… 우대)" asides in required lines vs. the rest of those lines."""
    aside, rest = [], []
    for text in required_quotes:
        groups = _preferred_asides(text)
        aside.extend(groups)
        rest.append(_PAREN.sub(lambda m: " " if m.group(1) in groups else m.group(0), text))
    return skill_key(" ".join(aside)), skill_key(" ".join(rest))


def _tech_names(name, posting_key):
    """Canonical names for techs the posting mentions, splitting "Unix/Linux"; concepts and unseen names drop."""
    out = []
    for part in split_skill_names(_clean_skill(name) or ""):
        match = lookup_skill(part)
        if match and match.category == "concept":
            continue
        # Korean tech names are graph aliases; other Korean phrases ("단위 테스트") are skills, not tech.
        if not match and _HANGUL.search(part):
            continue
        if not any(k in posting_key for k in skill_keys(part)):
            continue
        out.append(match.canonical if match else part)
    return out


def _only_in_preferred_aside(skill, aside_key, rest_key):
    keys = skill_keys(skill)
    return any(k in aside_key for k in keys) and not any(k in rest_key for k in keys)


def ground(raw, units):
    """Validate model output against the units and map it to the contract ① shape (plus `quote`)."""
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    if not isinstance(raw, dict) or raw.get("jd_status") != "OK":
        return _insufficient()
    known = {u["id"]: u["text"] for u in units}
    sections = raw.get("sections") if isinstance(raw.get("sections"), dict) else {}
    responsibility_ids = _ids(sections.get("RESPONSIBILITY"), known)
    culture_ids = _ids(sections.get("CULTURE"), known)

    posting_key = skill_key(" ".join(u["text"] for u in units))
    requirements, used, seen_lines = [], set(responsibility_ids), set()
    for item in raw.get("requirements") if isinstance(raw.get("requirements"), list) else []:
        if not isinstance(item, dict):
            continue
        uid = str(item.get("unit_id", "")).strip()
        kind = item.get("kind")
        if uid not in known or uid in used or kind not in KINDS:
            continue
        used.add(uid)
        # The same line pasted twice is one requirement.
        line_key = skill_key(_BULLET.sub("", known[uid]))
        if line_key in seen_lines:
            continue
        seen_lines.add(line_key)
        text = item.get("text") if isinstance(item.get("text"), str) and item["text"].strip() else known[uid]
        raw_skills = item.get("skills") if isinstance(item.get("skills"), list) else []
        skills = [s for n in raw_skills for s in _tech_names(n, posting_key)]
        requirements.append({"kind": kind, "text": display_text(text), "quote": known[uid],
            "skills": list(dict.fromkeys(skills))})
    if not requirements:
        return _insufficient()

    levels = {}

    def offer(skill, level):
        key = skill_key(skill)
        if key not in levels or LEVEL_RANK[level] < LEVEL_RANK[levels[key][1]]:
            levels[key] = (skill, level)

    for item in raw.get("tech_stack") if isinstance(raw.get("tech_stack"), list) else []:
        if not isinstance(item, dict) or item.get("level") not in LEVELS:
            continue
        for skill in _tech_names(item.get("skill"), posting_key):
            offer(skill, item["level"])
    for r in requirements:
        for skill in r["skills"]:
            offer(skill, r["kind"])
    # "RDBMS 경험 (MySQL 등 경험 우대)": a tech that required lines name only inside a preferred
    # aside is PREFERRED, even if a tech-tag list elsewhere mentions it.
    aside_key, rest_key = _aside_keys([r["quote"] for r in requirements if r["kind"] == "REQUIRED"])
    for key, (skill, level) in list(levels.items()):
        if level == "REQUIRED" and _only_in_preferred_aside(skill, aside_key, rest_key):
            levels[key] = (skill, "PREFERRED")

    job = raw.get("job") if raw.get("job") in JOBS else "OTHER"
    role = raw.get("role")
    if job == "DEVELOPER":
        role = role if role in DEVELOPER_ROLES else "OTHER_DEV"
    else:
        role = re.sub(r"\s+", " ", role).strip()[:40] if isinstance(role, str) and role.strip() else None
    exp = raw.get("experience_level") if isinstance(raw.get("experience_level"), dict) else {}
    exp_type = exp.get("type") if exp.get("type") in EXPERIENCE_TYPES else "UNKNOWN"
    years = exp.get("min_years")
    years = years if exp_type == "EXPERIENCED" and type(years) is int and 0 <= years <= 30 else None

    return {
        "jd_status": "OK", "job": job, "role": role,
        "experience_level": {"type": exp_type, "min_years": years},
        "responsibilities": [display_text(known[u], 120) for u in responsibility_ids],
        "requirements": requirements,
        "tech_stack": [{"skill": s, "level": lv} for s, lv in levels.values()],
        "culture_signals": [{"text": display_text(known[u], 80), "source": "JD", "source_url": None}
            for u in culture_ids],
    }


class JdAnalyzer:
    def __init__(self, predictor=None):
        self.injected = predictor is not None
        # Stored with each result so a model or prompt change can be told apart later.
        self.version = "injected"
        if predictor is None:
            import hashlib
            import dspy
            from modules.llm import REASONING_MODEL_NAME
            from signatures.jd_analysis import StructureJobPosting
            predictor = dspy.Predict(StructureJobPosting)
            prompt = hashlib.sha256((StructureJobPosting.__doc__ or "").encode("utf-8")).hexdigest()[:12]
            self.version = f"{REASONING_MODEL_NAME}#{prompt}"
        self.predict = predictor

    def _call(self, **inputs):
        try:
            if self.injected:
                return self.predict(**inputs)
            import dspy
            from modules.llm import use_reasoning_lm
            with use_reasoning_lm(), dspy.context(adapter=dspy.JSONAdapter()):
                return self.predict(**inputs, config={"cache": False})
        except Exception:
            raise JdAnalysisError("JD analysis provider call failed.") from None

    def analyze(self, company_name, position_name, description):
        """Blocking call. Run it off the event loop (asyncio.to_thread) in async code."""
        units = segment(description)
        if sum(len(u["text"]) for u in units) < 40:
            return _insufficient()
        result = self._call(company_name=company_name or "", position_name=position_name or "",
            units=json.dumps(units, ensure_ascii=False))
        return ground(getattr(result, "analysis", None), units)
