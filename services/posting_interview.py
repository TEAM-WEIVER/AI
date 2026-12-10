"""Posting-scoped interview input (WEI-16 ③): pick ② → ① → applicant once, then pin it in the snapshot.

The rows are read once on the first question and copied into `interview_sessions.portfolio_context`
so a later re-analysis of the posting never changes a running interview.
"""
from copy import deepcopy
from dataclasses import dataclass, field
import logging

from models.database import InterviewSession, PostingAnalysis, PostingJdAnalysis
from modules.portfolio_selection import eligible_candidates

logger = logging.getLogger(__name__)

POSTING_ANALYSIS = "POSTING_ANALYSIS"
JD_ANALYSIS = "JD_ANALYSIS"
APPLICANT = "APPLICANT"
SELECTION_STRATEGY = "posting_relevance"


@dataclass(frozen=True)
class PostingRequest:
    posting_public_id: str | None


@dataclass(frozen=True)
class PostingInput:
    source: str
    requested_posting_public_id: str | None
    submission_version: int | None = None
    analyzer_version: str | None = None
    job: str | None = None
    role: str | None = None
    profile_text: str | None = None
    starters: list[dict] = field(default_factory=list)
    focus: list[dict] = field(default_factory=list)
    sources: dict = field(default_factory=dict)
    requirements: list[dict] = field(default_factory=list)


def _starter(project):
    """A ② portfolio project in the snapshot starter shape (same keys as services.portfolio._starter)."""
    if not isinstance(project, dict) or not isinstance(project.get("starter"), dict):
        return None
    starter = project["starter"]
    reason = starter.get("selection_reason")
    warning_pages = reason.get("attribution_warning_pages", []) if isinstance(reason, dict) else []
    pages = project.get("source_pages")
    return {"starter_id": starter.get("id"), "group_id": project.get("id"), "project_id": project.get("id"),
            "project_title": project.get("title"), "question": starter.get("question"),
            "purpose": starter.get("purpose"), "project_text": project.get("content"),
            "source_pages": list(pages) if isinstance(pages, list) else pages,
            "evidence": deepcopy(starter.get("evidence")), "selection_reason": deepcopy(reason),
            "warning_pages": deepcopy(warning_pages), "source_kind": project.get("source_kind"),
            "kind": project.get("kind")}


def posting_starters(projects: list[dict]) -> list[dict]:
    """The first valid project of ②'s relevance order as the one starter, or none."""
    mapped = [s for s in (_starter(p) for p in projects or []) if s is not None]
    return eligible_candidates(mapped)[:1]


def _owned(row, applicant_id):
    from services.portfolio import PortfolioSelectionError
    if row.applicant_id != applicant_id:
        raise PortfolioSelectionError("Interview posting owner mismatch.")
    return row


def resolve_posting_input(db, applicant_id: int, request: PostingRequest) -> PostingInput:
    """Short read of the ② then ① row for the requested posting. Never mutates; the caller commits."""
    key = request.posting_public_id
    if key is None:
        return PostingInput(source=APPLICANT, requested_posting_public_id=None)
    key = str(key)
    row = db.query(PostingAnalysis).filter(PostingAnalysis.posting_public_id == key) \
        .populate_existing().one_or_none()
    if row is not None:
        _owned(row, applicant_id)
        result = row.completed_result or {}
        insufficient = row.jd_status == "INSUFFICIENT"  # No requirements: documents and portfolio only.
        items = (row.coverage or {}).get("items") or []
        return PostingInput(
            source=POSTING_ANALYSIS, requested_posting_public_id=key,
            submission_version=row.submission_version, analyzer_version=row.analyzer_version,
            job=result.get("job"), role=result.get("role"), profile_text=row.documents["profile_text"],
            starters=posting_starters(row.portfolio_projects),
            focus=[] if insufficient else deepcopy(row.interview_focus or []),
            sources={} if insufficient else {i["requirement_id"]: list(i.get("sources") or []) for i in items})
    row = db.query(PostingJdAnalysis).filter(PostingJdAnalysis.posting_public_id == key) \
        .populate_existing().one_or_none()
    if row is not None:
        _owned(row, applicant_id)
        result = row.completed_result or {}
        return PostingInput(source=JD_ANALYSIS, requested_posting_public_id=key, job=result.get("job"),
                            role=result.get("role"), requirements=deepcopy(result.get("requirements") or []))
    return PostingInput(source=APPLICANT, requested_posting_public_id=key)


def posting_snapshot(posting: PostingInput, topics: list[dict]) -> dict:
    """The `posting` object pinned in the interview snapshot."""
    return {"requested_posting_public_id": posting.requested_posting_public_id, "source": posting.source,
            "submission_version": posting.submission_version, "analyzer_version": posting.analyzer_version,
            "job": posting.job, "role": posting.role, "topics": deepcopy(topics)}


def log_pinned(interview_session_id, applicant_id, posting: dict) -> None:
    """One line per pin, identifiers only."""
    logger.info("Pinned interview posting input. interview_session_id=%s applicant_id=%s posting_public_id=%s "
                "source=%s submission_version=%s requirement_ids=%s", interview_session_id, applicant_id,
                posting.get("requested_posting_public_id"), posting.get("source"),
                posting.get("submission_version"), [t.get("requirement_id") for t in posting.get("topics") or []])


def log_not_pinned(interview_session_id, applicant_id, posting_public_id) -> None:
    """A session pinned before ③ (or by the internal API) keeps its applicant-level input."""
    logger.info("Interview snapshot has no posting input; continuing applicant-level. interview_session_id=%s "
                "applicant_id=%s posting_public_id=%s", interview_session_id, applicant_id, posting_public_id)


def assert_session_posting(db, session_id: str, posting_public_id: str | None) -> None:
    """Later question and report requests must name the posting the session pinned (null included).

    A session pinned WITH an id rejects a different id and a null request. A session pinned with a null id
    (first question sent before Spring started sending it), a missing session, or a snapshot without `posting`
    (pinned before ③ or by the internal API) is not checked and stays applicant-level.
    """
    from services.portfolio import PortfolioSelectionError
    row = db.query(InterviewSession).filter(InterviewSession.external_session_id == str(session_id)).one_or_none()
    snapshot = row.portfolio_context if row is not None else None
    posting = snapshot.get("posting") if isinstance(snapshot, dict) else None
    if not isinstance(posting, dict):
        return
    if posting.get("requested_posting_public_id") is None:
        return
    requested = None if posting_public_id is None else str(posting_public_id)
    if posting.get("requested_posting_public_id") != requested:
        logger.warning("Interview posting mismatch. interview_session_id=%s pinned_posting_public_id=%s "
                       "posting_public_id=%s", session_id, posting.get("requested_posting_public_id"), requested)
        raise PortfolioSelectionError("Interview posting mismatch.")
