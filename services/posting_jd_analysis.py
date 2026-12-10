"""Stored result and idempotency for POSTING_JD_ANALYSIS_REQUESTED (WEI-16 ①).

One row per posting keeps the latest analysis. The same posting text is answered from the
row without another model call; a newer edit replaces it; an older edit that arrives late
is dropped.
"""
from dataclasses import dataclass
from datetime import timezone
import hashlib
import json

from models.database import PostingJdAnalysis
from services.analysis_errors import SubmissionConflictError

_analyzer = None


@dataclass(frozen=True)
class PostingLookup:
    obsolete: bool = False
    completed_result: dict | None = None


def input_fingerprint(data):
    content = {"company_name": data.company_name, "position_name": data.position_name,
               "description": data.description}
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def analyze_posting(data):
    """Blocking model call; run it with asyncio.to_thread. Provider failures become LLM_UNAVAILABLE."""
    global _analyzer
    from modules.jd_analysis import JdAnalysisError, JdAnalyzer
    if _analyzer is None:
        _analyzer = JdAnalyzer()
    try:
        return _analyzer.analyze(data.company_name, data.position_name, data.description), _analyzer.version
    except JdAnalysisError as error:
        error.analysis_stage, error.analysis_code = "JD_ANALYSIS", "LLM_UNAVAILABLE"
        raise


def completed_result(data, analysis):
    """Map the analyzer output to the POSTING_JD_ANALYSIS_COMPLETED data (requirement ids, no quotes)."""
    counters = {"REQUIRED": 0, "PREFERRED": 0}
    requirements = []
    for item in analysis["requirements"]:
        counters[item["kind"]] += 1
        prefix = "R" if item["kind"] == "REQUIRED" else "P"
        requirements.append({"requirement_id": f"{prefix}{counters[item['kind']]}", "kind": item["kind"],
                             "text": item["text"], "skills": list(item.get("skills", []))})
    return {
        "applicant_id": data.applicant_id, "posting_public_id": str(data.posting_public_id),
        "outcome": "SUCCEEDED", "error": None, "jd_status": analysis["jd_status"],
        "job": analysis["job"], "role": analysis["role"], "experience_level": analysis["experience_level"],
        "responsibilities": list(analysis["responsibilities"]), "requirements": requirements,
        "tech_stack": list(analysis["tech_stack"]), "culture_signals": list(analysis["culture_signals"]),
    }


def _stored_at(row):
    stored_at = row.request_occurred_at
    if stored_at.tzinfo is None:  # SQLite drops the offset; the column stores UTC.
        stored_at = stored_at.replace(tzinfo=timezone.utc)
    return stored_at


def _check(row, request_event, fingerprint):
    """Decide what an existing row means for this request: replay, drop, or (None) analyze."""
    data = request_event.data
    if row.applicant_id != data.applicant_id:
        raise SubmissionConflictError("The posting belongs to another applicant.")
    if row.input_sha256 == fingerprint:
        return PostingLookup(completed_result=row.completed_result)
    if _stored_at(row) > request_event.occurred_at:
        return PostingLookup(obsolete=True)
    return None


def _replay(row, request_event):
    """The same text sent again later is the newest request: an older edit arriving after it is stale."""
    if request_event.occurred_at > _stored_at(row):
        row.request_occurred_at = request_event.occurred_at
        row.request_event_id = request_event.event_id
    return row.completed_result


def _locked_row(db, request_event):
    key = str(request_event.data.posting_public_id)
    return db.query(PostingJdAnalysis).filter(PostingJdAnalysis.posting_public_id == key) \
        .with_for_update().populate_existing().one_or_none()


def find_result(db, request_event):
    """Look up a stored answer before calling the model, under a row lock. Caller commits.

    A replay moves the row's ordering point to this request, so the caller must commit
    before replying; obsolete or not-found results leave the row unchanged.
    """
    row = _locked_row(db, request_event)
    found = _check(row, request_event, input_fingerprint(request_event.data)) if row is not None else None
    if found is not None and found.completed_result is not None:
        found = PostingLookup(completed_result=_replay(row, request_event))
        db.flush()
    return found or PostingLookup()


def save_result(db, request_event, analysis, analyzer_version):
    """Store the analysis under a row lock and return the reply to send, or None if it is obsolete.

    A concurrent delivery may have stored the same posting meanwhile: its result wins and is
    reused, so both deliveries reply with the same requirement ids.
    """
    data = request_event.data
    fingerprint = input_fingerprint(data)
    row = _locked_row(db, request_event)
    if row is not None:
        found = _check(row, request_event, fingerprint)
        if found is not None:
            if found.obsolete:
                return None
            result = _replay(row, request_event)
            db.flush()
            return result
    else:
        row = PostingJdAnalysis(posting_public_id=str(data.posting_public_id))
        db.add(row)
    result = completed_result(data, analysis)
    row.applicant_id = data.applicant_id
    row.request_event_id = request_event.event_id
    row.request_occurred_at = request_event.occurred_at
    row.input_sha256 = fingerprint
    row.jd_status = analysis["jd_status"]
    row.analysis = analysis
    row.completed_result = result
    row.analyzer_version = analyzer_version
    db.flush()
    return result
