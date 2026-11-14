"""AI-owned extraction checkpoint and completed response for one submission."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import logging

from models.database import (ApplicantProfile, ApplicantAnalysisState, PortfolioGroup,
                             UserEmbedding, UserSkillKeyword)
from modules.portfolio import PortfolioProcessingError
from modules.portfolio_documents import extract_s3_portfolio_document
from services.portfolio import completed_analysis_result, run_db_task


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisCheckpoint:
    obsolete: bool = False
    completed_result: dict | None = None


def submission_fingerprint(event):
    data = event.data.model_dump(mode="json")
    # An empty default must not invalidate submissions stored before awards.
    # Nonempty awards participate in the immutable input, in their given order.
    if not data.get("awards"):
        data.pop("awards", None)
    content = json.dumps(data, sort_keys=True,
                         ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def current_state(db, applicant_id):
    return db.query(ApplicantAnalysisState).filter(
        ApplicantAnalysisState.applicant_id == applicant_id).populate_existing().one_or_none()


def stored_checkpoint(db, event):
    state = current_state(db, event.data.applicant_id)
    if state is None or event.data.submission_version > state.submission_version:
        return None
    if event.data.submission_version < state.submission_version:
        return AnalysisCheckpoint(obsolete=True)
    if state.input_sha256 != submission_fingerprint(event):
        raise ValueError("Analysis submission version input changed.")
    return AnalysisCheckpoint(completed_result=completed_analysis_result(state))


async def extract_submission_document(event):
    portfolio = event.data.portfolio
    if portfolio is None or portfolio.file is None:
        return "none", None
    file = portfolio.file
    try:
        document = await asyncio.to_thread(extract_s3_portfolio_document,
                                          file.bucket, file.key, file.version_id)
    except PortfolioProcessingError:
        logger.warning("Portfolio unavailable. applicant_id=%s submission_version=%s event_id=%s",
                       event.data.applicant_id, event.data.submission_version, event.event_id)
        return "unavailable", None
    return "pdf", document


def persist_checkpoint(db, event, portfolio_status, document, embedding):
    """Caller commits. Serialize replacement after extraction and embedding."""
    data = event.data
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
        from sqlalchemy import text
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        db.execute(insert(ApplicantProfile).values(applicant_id=data.applicant_id)
                   .on_conflict_do_nothing(index_elements=["applicant_id"]))
    else:
        if db.query(ApplicantProfile).filter(ApplicantProfile.applicant_id == data.applicant_id).one_or_none() is None:
            db.add(ApplicantProfile(applicant_id=data.applicant_id))
            db.flush()

    profile = db.query(ApplicantProfile).filter(
        ApplicantProfile.applicant_id == data.applicant_id).populate_existing().with_for_update().one()
    existing = stored_checkpoint(db, event)
    if existing is not None:
        return existing

    profile.applicant_name = data.applicant_name
    profile.educations = [item.model_dump() for item in data.educations]
    profile.experiences = [item.model_dump() for item in data.experiences]
    profile.certifications = list(data.certifications)
    profile.essays = [item.model_dump() for item in data.essay]
    profile.awards = [item.model_dump() for item in data.awards]

    row = db.query(UserEmbedding).filter(UserEmbedding.user_id == data.applicant_id,
                                         UserEmbedding.category == "profile").first()
    if row is None:
        row = UserEmbedding(user_id=data.applicant_id, category="profile")
        db.add(row)
    row.user_name = data.applicant_name
    row.original_text, row.embedding = embedding

    state = current_state(db, data.applicant_id)
    if state is None:
        state = ApplicantAnalysisState(applicant_id=data.applicant_id)
        db.add(state)
    state.submission_version = data.submission_version
    state.request_event_id = event.event_id
    state.request_occurred_at = event.occurred_at
    state.input_sha256 = submission_fingerprint(event)
    state.portfolio_status = portfolio_status
    state.portfolio_file = (dict(data.portfolio.file.model_dump(), portfolio_id=data.portfolio.portfolio_id)
                           if data.portfolio is not None and data.portfolio.file is not None else None)
    state.document = document
    state.completed_result = None
    # Only live results expire. Interview sessions own detached source snapshots.
    db.query(PortfolioGroup).filter(PortfolioGroup.applicant_id == data.applicant_id).delete(synchronize_session=False)
    db.query(UserSkillKeyword).filter(UserSkillKeyword.user_id == data.applicant_id).delete(synchronize_session=False)
    db.flush()
    return AnalysisCheckpoint()


async def prepare_submission(db, event, profile_text, encoder):
    existing = await run_db_task(stored_checkpoint, db, event)
    if existing is not None:
        return existing
    status, document = await extract_submission_document(event)
    vector = await asyncio.to_thread(encoder, profile_text or f"{event.data.applicant_name} profile",
                                     convert_to_numpy=True)
    return await run_db_task(persist_checkpoint, db, event, status, document, (profile_text, vector.tolist()))


def complete_submission(db, event, result):
    state = current_state(db, event.data.applicant_id)
    if (state is None or state.submission_version != event.data.submission_version
            or state.input_sha256 != submission_fingerprint(event)):
        raise ValueError("Analysis submission changed before completion.")
    if state.completed_result is not None:
        return completed_analysis_result(state)
    state.completed_result = dict(deepcopy(result), portfolio_status=state.portfolio_status)
    db.flush()
    return completed_analysis_result(state)
