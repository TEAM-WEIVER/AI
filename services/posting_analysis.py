"""Stored result and submission-version idempotency for POSTING_ANALYSIS_REQUESTED (WEI-16 ②).

One row per posting keeps the latest submission. Ordering is by submission_version (not
occurred_at): the same version and content is answered from the row, a higher version
replaces it, a lower version arriving late is dropped.
"""
from dataclasses import dataclass
import hashlib
import json

from models.database import PostingAnalysis
from services.analysis_errors import SubmissionConflictError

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
