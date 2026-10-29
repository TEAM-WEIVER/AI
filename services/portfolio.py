"""Analyze and atomically replace the latest portfolio groups and starters."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from sqlalchemy import text as sql_text

from models.database import ApplicantProfile, PortfolioGroup, PortfolioStarterQuestion
from modules.portfolio_documents import document_from_text, extract_portfolio_document
from modules.portfolio_projects import build_projects
from modules.portfolio_starters import DirectStarterQuestionPipeline


class PortfolioSelectionError(ValueError):
    pass


@dataclass(frozen=True)
class PortfolioAnalysis:
    group_ids: list[str]
    source_kind: str
    portfolio_text: str


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


async def run_db_task(function, *args, **kwargs):
    """Keep blocking DB work off-loop and finish it before cancellation closes DB."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.shield(task)
            except (asyncio.CancelledError, Exception):
                pass
        if not task.cancelled():
            task.exception()
        raise


def _lock_applicant(db, applicant_id):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(sql_text("SET LOCAL lock_timeout = '10s'"))
    return db.query(ApplicantProfile).filter(ApplicantProfile.applicant_id == applicant_id).with_for_update().one()


async def lock_applicant(db, applicant_id):
    return await run_db_task(_lock_applicant, db, applicant_id)


def current_groups(db, applicant_id):
    groups = db.query(PortfolioGroup).filter(PortfolioGroup.applicant_id == applicant_id).populate_existing().all()
    return sorted(groups, key=lambda g: (min(g.source_pages), g.id))


def _analysis(groups):
    return PortfolioAnalysis([g.id for g in groups], "pdf" if any(g.file_key for g in groups) else "profile",
                             "\n\n".join(g.content for g in groups))


def _existing_result(groups, event_id, file_key, occurred_at):
    if not groups:
        return None
    if groups[0].request_event_id == event_id:
        if groups[0].file_key != file_key:
            raise PortfolioSelectionError("Analysis request source changed.")
        return _analysis(groups)
    if occurred_at is not None and groups[0].request_occurred_at is not None:
        incoming, current = utc(occurred_at), utc(groups[0].request_occurred_at)
        if incoming < current:
            return _analysis(groups)  # A delayed delivery must not restore an older PDF.
        if incoming == current:
            raise PortfolioSelectionError("Different analysis requests have an ambiguous identical timestamp.")
    return None


def _selection_reason(project, question):
    result = deepcopy(question["selection_reason"])
    # Attribution limitations belong to the reason, not source_pages or model metadata.
    mixed = [p["page"] for p in project["pages"] if p.get("mixed")]
    if mixed:
        result["attribution_warning_pages"] = mixed
    return result


async def prepare_portfolio(db, applicant_id, request_event_id, file_key, profile_text, occurred_at=None):
    groups = await run_db_task(current_groups, db, applicant_id)
    existing = _existing_result(groups, request_event_id, file_key, occurred_at)
    if existing:
        return existing
    if not file_key and groups and any(g.file_key for g in groups):
        return _analysis(groups)
    if file_key:
        document = await asyncio.to_thread(extract_portfolio_document, file_key)
    else:
        document = document_from_text(profile_text, "profile")
        if len(groups) == 1 and groups[0].content == document["full_text"]:
            return _analysis(groups)
    projects = build_projects(document)
    generator = DirectStarterQuestionPipeline()
    generated = [await asyncio.to_thread(generator.forward, project) for project in projects]
    # No row lock is held while downloading, parsing or generating questions.
    # The caller owns commit/rollback; all replacements are in one savepoint.
    await lock_applicant(db, applicant_id)
    latest = await run_db_task(current_groups, db, applicant_id)
    existing = _existing_result(latest, request_event_id, file_key, occurred_at)
    if existing:
        return existing
    if not file_key and latest and any(g.file_key for g in latest):
        return _analysis(latest)
    event_time = utc(occurred_at) if occurred_at is not None else datetime.now(timezone.utc)
    with db.begin_nested():
        db.query(PortfolioGroup).filter(PortfolioGroup.applicant_id == applicant_id).delete(synchronize_session=False)
        inserted = []
        for project, question in zip(projects, generated, strict=True):
            group = PortfolioGroup(id=str(uuid.uuid4()), applicant_id=applicant_id, group_type=project["kind"],
                title=question["project_title"], content=project["text"], source_pages=sorted({p["page"] for p in project["pages"]}),
                file_key=file_key, appeal_points=[], request_event_id=request_event_id, request_occurred_at=event_time)
            db.add(group)
            db.flush()
            db.add(PortfolioStarterQuestion(id=str(uuid.uuid4()), group_id=group.id, question=question["question"],
                purpose=question["purpose"], selection_reason=_selection_reason(project, question), evidence=question["evidence"]))
            inserted.append(group)
        db.flush()
    return _analysis(inserted)
