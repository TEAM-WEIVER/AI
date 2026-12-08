"""Judge which posting requirements the applicant's documents evidence (WEI-16 contract ②).

Documents become numbered units (RS resume, ES essay, PF portfolio). The model only points at unit
ids; code drops unknown ids, derives `sources` from the ids and demotes unsupported verdicts.
"""
import json

from modules.jd_analysis import split_lines

MAX_UNIT_CHARS = 60_000
SOURCE_BY_PREFIX = {"RS": "RESUME", "ES": "ESSAY", "PF": "PORTFOLIO"}
STATUSES = ("MET", "PARTIAL", "NOT_EVIDENCED")
NOTE_LIMIT = 200


class CoverageJudgeError(RuntimeError):
    """The provider call failed or returned nothing usable. Message carries no document text."""


def build_units(data, portfolio_document):
    """Numbered document lines in RS -> ES -> PF order; the first line past the cap ends the list."""
    entries = {"RS": [], "ES": [], "PF": []}
    for edu in data.educations:
        parts = [edu.school_name, edu.major, edu.education_level, edu.graduation_status]
        entries["RS"].append(("학력: " + " ".join(p for p in parts if p), None))
    for exp in data.experiences:
        entries["RS"].append((f"경력: {exp.experience_name} · {exp.position_title} · {exp.employment_type}"
                             f" · {exp.start_date}~{exp.end_date or '현재'}", None))
        entries["RS"].extend((line, None) for line in split_lines(exp.responsibilities))
    for name in data.certifications:
        entries["RS"].append((f"자격증: {name}", None))
    for award in data.awards:
        who = f"{award.issuer}, {award.award_date}" if award.issuer else award.award_date
        entries["RS"].append((f"수상: {award.award_name} ({who})", None))
    for item in data.essay:
        entries["ES"].extend((line, None) for line in split_lines(item.answer))
    for page in (portfolio_document or {}).get("pages", []):
        entries["PF"].extend((line, page["page"]) for line in split_lines(page.get("cleaned")))

    units, total, truncated = [], 0, False
    for prefix in ("RS", "ES", "PF"):
        for number, (text, page) in enumerate(entries[prefix], 1):
            if total + len(text) > MAX_UNIT_CHARS:
                return units, True
            total += len(text)
            units.append({"id": f"{prefix}{number}", "text": text, "page": page})
    return units, truncated


def _item(requirement, status, ids, texts, note):
    sources = {SOURCE_BY_PREFIX[i[:2]] for i in ids if i[:2] in SOURCE_BY_PREFIX}
    return {"requirement_id": requirement["requirement_id"], "kind": requirement["kind"],
            "text": requirement["text"], "skills": requirement.get("skills", []), "status": status,
            "evidence_unit_ids": ids, "evidence_quotes": [texts[i] for i in ids],
            "sources": [s for s in SOURCE_BY_PREFIX.values() if s in sources], "note": note}


def validate_coverage(raw, requirements, units):
    """One item per requirement, in order, grounded in known unit ids."""
    if not isinstance(raw, list):
        raise CoverageJudgeError("Coverage output was not a list.")
    texts = {u["id"]: u["text"] for u in units}
    wanted = {r["requirement_id"] for r in requirements}
    first = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        rid = entry.get("requirement_id")
        if isinstance(rid, str) and rid in wanted and rid not in first:
            first[rid] = entry
    items = []
    for requirement in requirements:
        entry = first.get(requirement["requirement_id"], {})
        status = entry.get("status") if entry.get("status") in STATUSES else "NOT_EVIDENCED"
        ids = []
        for value in entry.get("evidence_unit_ids") if isinstance(entry.get("evidence_unit_ids"), list) else []:
            uid = str(value).strip()
            if uid in texts and uid not in ids:
                ids.append(uid)
        if status == "NOT_EVIDENCED" or not ids:
            status, ids = "NOT_EVIDENCED", []
        note = entry.get("note")
        note = note.strip()[:NOTE_LIMIT] if isinstance(note, str) else ""
        items.append(_item(requirement, status, ids, texts, note))
    return items


def coverage_reply(items):
    return [{k: item[k] for k in ("requirement_id", "kind", "text", "status", "sources")} for item in items]


class CoverageJudge:
    def __init__(self, predictor=None):
        self.injected = predictor is not None
        # Stored with each result so a model or prompt change can be told apart later.
        self.version = "injected"
        if predictor is None:
            import hashlib
            import dspy
            from modules.llm import REASONING_MODEL_NAME
            from signatures.posting_coverage import JudgeRequirementCoverage
            predictor = dspy.Predict(JudgeRequirementCoverage)
            import json
            from signatures.posting_coverage import CoverageEntry
            # The prompt text and the output contract both change what the model is asked for.
            contract = "\n".join((
                JudgeRequirementCoverage.__doc__ or "",
                json.dumps(CoverageEntry.model_json_schema(), sort_keys=True, ensure_ascii=False),
                str(JudgeRequirementCoverage.model_fields["coverage"].json_schema_extra or {}),
                str(JudgeRequirementCoverage.model_fields["coverage"].description or "")))
            prompt = hashlib.sha256(contract.encode("utf-8")).hexdigest()[:12]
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
            raise CoverageJudgeError("Requirement coverage provider call failed.") from None

    def judge(self, requirements, units):
        """Blocking call. Run it off the event loop (asyncio.to_thread) in async code."""
        if not requirements:
            return []
        if not units:
            return validate_coverage([], requirements, units)
        result = self._call(
            requirements=json.dumps([{k: r.get(k) for k in ("requirement_id", "kind", "text", "skills")}
                                     for r in requirements], ensure_ascii=False),
            units=json.dumps([{"id": u["id"], "text": u["text"]} for u in units], ensure_ascii=False))
        raw = getattr(result, "coverage", None)
        raw = [e.model_dump() if hasattr(e, "model_dump") else e for e in raw] if isinstance(raw, list) else raw
        return validate_coverage(raw, requirements, units)
