"""Stored result and submission-version idempotency for POSTING_ANALYSIS_REQUESTED (WEI-16 ②).

One row per posting keeps the latest submission. Ordering is by submission_version (not
occurred_at): the same version and content is answered from the row, a higher version
replaces it, a lower version arriving late is dropped.
"""
import asyncio
from dataclasses import dataclass
import hashlib
import json
import uuid

from models.database import PostingAnalysis
from models.event_queue import EventType, PostingJdAnalysisRequestedData, PostingJdAnalysisRequestedEvent
from modules.portfolio_projects import build_projects
from modules.portfolio_starters import DIRECT_PROMPT_VERSION, DirectStarterQuestionPipeline, StarterGenerationError
from services import posting_jd_analysis
from services.analysis_errors import SubmissionConflictError, analysis_stage
from services.portfolio import _selection_reason, run_db_task

RECORD_KEYS = ("jd_input_sha256", "jd_status", "portfolio_status", "portfolio_issue", "documents", "coverage",
               "interview_focus", "portfolio_projects", "skill_tags", "completed_result", "analyzer_version")


@dataclass(frozen=True)
class StoredAnalysis:
    obsolete: bool = False
    completed_result: dict | None = None


def submission_fingerprint(event):
    content = json.dumps(event.data.model_dump(mode="json"), sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _check(row, event):
    """What an existing row means for this request: conflict (raises), obsolete, replay, or analyze."""
    data = event.data
    if row.applicant_id != data.applicant_id:
        raise SubmissionConflictError("The posting belongs to another applicant.")
    if data.submission_version < row.submission_version:
        return StoredAnalysis(obsolete=True)
    if data.submission_version == row.submission_version:
        if row.input_sha256 != submission_fingerprint(event):
            raise SubmissionConflictError("The submission version was already used with other content.")
        return StoredAnalysis(completed_result=row.completed_result)
    return None


def _locked_row(db, event):
    key = str(event.data.posting_public_id)
    return db.query(PostingAnalysis).filter(PostingAnalysis.posting_public_id == key) \
        .with_for_update().populate_existing().one_or_none()


def find_stored(db, event):
    """Look up a stored answer before analyzing, under a row lock. Never mutates the row; caller rolls back."""
    row = _locked_row(db, event)
    found = _check(row, event) if row is not None else None
    return found or StoredAnalysis()


def save_analysis(db, event, record):
    """Store the analysis under a row lock and return the reply to send, or None if it is obsolete.

    A concurrent delivery may have stored the same submission meanwhile: its reply wins.
    Flushes only; the caller commits.
    """
    data = event.data
    row = _locked_row(db, event)
    if row is not None:
        found = _check(row, event)
        if found is not None:
            return None if found.obsolete else found.completed_result
    else:
        row = PostingAnalysis(posting_public_id=str(data.posting_public_id))
        db.add(row)
    row.applicant_id = data.applicant_id
    row.submission_version = data.submission_version
    row.request_event_id = event.event_id
    row.request_occurred_at = event.occurred_at
    row.input_sha256 = submission_fingerprint(event)
    for key in RECORD_KEYS:
        setattr(row, key, record[key])
    db.flush()
    return record["completed_result"]


_judge = None
_starters = None


def jd_request(event):
    """The ① request for the posting inside a ② request: same event id and time, JD fields only."""
    data = event.data
    return PostingJdAnalysisRequestedEvent(
        event_id=event.event_id, event_type=EventType.POSTING_JD_ANALYSIS_REQUESTED,
        correlation_id=getattr(event, "correlation_id", None), occurred_at=event.occurred_at,
        data=PostingJdAnalysisRequestedData(
            applicant_id=data.applicant_id, posting_public_id=data.posting_public_id,
            company_name=data.posting.company_name, position_name=data.posting.position_name,
            description=data.posting.description))


async def resolve_jd(db, event):
    """The ① reply for this posting: reuse the stored one or analyze it. Sends no ① reply.

    A newer edit already stored (obsolete for ①) is left alone and the answer for this request's own
    text is used from memory. Ends with no open transaction.
    """
    jd_event = jd_request(event)
    with analysis_stage("JD_ANALYSIS"):
        found = await run_db_task(posting_jd_analysis.find_result, db, jd_event)
        if found.completed_result is not None and not found.obsolete:
            await run_db_task(db.commit)  # A replay moves the row's ordering point.
            return found.completed_result
        await run_db_task(db.rollback)
        analysis, version = await asyncio.to_thread(posting_jd_analysis.analyze_posting, jd_event.data)
        if not found.obsolete:
            saved = await run_db_task(posting_jd_analysis.save_result, db, jd_event, analysis, version)
            if saved is not None:
                await run_db_task(db.commit)
                return saved
            await run_db_task(db.rollback)
        return posting_jd_analysis.completed_result(jd_event.data, analysis)


def judge_coverage(requirements, units):
    """Blocking. Returns the validated coverage items and the judge version."""
    global _judge
    from modules.requirement_coverage import CoverageJudge, CoverageJudgeError
    if _judge is None:
        _judge = CoverageJudge()
    try:
        return _judge.judge(requirements, units), _judge.version
    except CoverageJudgeError as error:
        error.analysis_stage, error.analysis_code = "ANALYSIS", "LLM_UNAVAILABLE"
        raise


def generate_portfolio_projects(document):
    """Blocking. Projects of this posting's portfolio, each with one starter question."""
    global _starters
    # A blank submission has nothing to ask about; it is a result, not a provider failure.
    if not any((page.get("cleaned") or "").strip() for page in document.get("pages") or []):
        return []
    if _starters is None:
        _starters = DirectStarterQuestionPipeline()
    projects = []
    try:
        for project in build_projects(document):
            question = _starters.forward(project)
            if not isinstance(question, dict) or not question.get("question"):
                continue
            projects.append({
                "id": str(uuid.uuid4()), "kind": project["kind"], "title": question["project_title"],
                "content": project["text"], "source_pages": sorted({p["page"] for p in project["pages"]}),
                "source_kind": document["source_kind"], "relevance": 0,
                "starter": {"id": str(uuid.uuid4()), "question": question["question"],
                            "purpose": question["purpose"], "evidence": question["evidence"],
                            "selection_reason": _selection_reason(project, question)}})
    except StarterGenerationError as error:
        error.analysis_stage, error.analysis_code = "PORTFOLIO_ANALYSIS", "LLM_UNAVAILABLE"
        raise
    return projects


def analysis_record(event, *, jd, units_truncated, coverage, judge_version, focus, projects, skill_tags,
                    portfolio_status, portfolio_issue, profile_text):
    """Everything save_analysis stores for one finished analysis, including the reply to send."""
    from modules.requirement_coverage import coverage_reply
    data = event.data
    completed = {
        "applicant_id": data.applicant_id, "posting_public_id": str(data.posting_public_id),
        "submission_version": data.submission_version, "outcome": "SUCCEEDED", "error": None,
        "jd_status": jd["jd_status"], "job": jd["job"], "role": jd["role"], "skill_tags": list(skill_tags),
        "portfolio_status": portfolio_status, "portfolio_issue": portfolio_issue,
        "requirement_coverage": coverage_reply(coverage)}
    file = data.portfolio.file if data.portfolio is not None else None
    return {
        "jd_input_sha256": posting_jd_analysis.input_fingerprint(data.posting),
        "jd_status": jd["jd_status"], "portfolio_status": portfolio_status, "portfolio_issue": portfolio_issue,
        "documents": {
            "profile_text": profile_text,
            "educations": [e.model_dump(mode="json") for e in data.educations],
            "experiences": [e.model_dump(mode="json") for e in data.experiences],
            "certifications": list(data.certifications),
            "awards": [a.model_dump(mode="json") for a in data.awards],
            "essay": [{"question": i.question, "answer": i.answer} for i in data.essay],
            "portfolio_file": file.model_dump(mode="json") if file is not None else None},
        "coverage": {"items": coverage, "truncated": units_truncated, "judge_version": judge_version},
        "interview_focus": focus, "portfolio_projects": projects, "skill_tags": list(skill_tags),
        "completed_result": completed, "analyzer_version": f"{judge_version}+{DIRECT_PROMPT_VERSION}"[:120]}
