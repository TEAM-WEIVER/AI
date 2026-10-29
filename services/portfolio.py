"""Latest portfolio groups and starter questions; interview sources are snapshots."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import re
import uuid

from sqlalchemy import text as sql_text
from sqlalchemy.exc import IntegrityError

from models.database import ApplicantProfile, InterviewQuestion, InterviewSession, PortfolioGroup, PortfolioStarterQuestion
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


@dataclass(frozen=True)
class PortfolioInterviewContext:
    interview_session_id: str
    applicant_id: int
    technical_question_count: int
    profile_text: str
    starters: list[dict]

    @property
    def starter_ids(self):
        return [q["starter_id"] for q in self.starters]

    @property
    def bank_id(self):
        # Compatibility for the existing internal API; no bank table is used.
        return None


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


def pool_rows(db, applicant_id):
    rows = db.query(PortfolioStarterQuestion, PortfolioGroup).join(PortfolioGroup, PortfolioStarterQuestion.group_id == PortfolioGroup.id).filter(
        PortfolioGroup.applicant_id == applicant_id).all()
    return sorted(rows, key=lambda row: (min(row[1].source_pages), row[1].id))


def question_pool(db, applicant_id):
    questions = []
    for q, group in pool_rows(db, applicant_id):
        reference=q.selection_reason.get("project_reference",{})
        questions.append({"id": q.id, "group_id": group.id, "source_pages": list(group.source_pages),
            "project_id": group.id, "project_title": group.title, "candidate_title": None,
            "title_verified": (reference.get("kind")=="source_name" or reference.get("verbatim") is True)
                and reference.get("label")==group.title,
            "kind": group.group_type, "purpose": q.purpose, "question": q.question, "target_technology": None,
            "evidence": q.evidence, "selection_reason": q.selection_reason,
            "generation_mode": "template_fallback" if q.selection_reason.get("fallback_reason") else "generated",
            "warning_pages": q.selection_reason.get("attribution_warning_pages", [])})
    return {"bank_id": None, "questions": questions}


def _session(db, session_id):
    return db.query(InterviewSession).filter(InterviewSession.external_session_id == str(session_id)).one_or_none()


def _context(row):
    value = row.portfolio_context
    if not isinstance(value, dict) or not isinstance(value.get("starters"), list):
        raise PortfolioSelectionError("Interview portfolio snapshot is unavailable.")
    size = value.get("technical_question_count")
    if type(size) is not int or not 1 <= size <= 30 or value["starters"] and len(value["starters"]) != size:
        raise PortfolioSelectionError("Interview portfolio snapshot is invalid.")
    return PortfolioInterviewContext(row.external_session_id, row.user_id, size, value.get("profile_text", ""), deepcopy(value["starters"]))


def _check_selection(context, applicant_id, count, starter_ids):
    if context.applicant_id != applicant_id:
        raise PortfolioSelectionError("Interview session owner mismatch.")
    if (starter_ids is not None and list(map(str, starter_ids)) != context.starter_ids
            or count is not None and count != context.technical_question_count):
        raise PortfolioSelectionError("Interview selection is already frozen.")
    return context


def _starter(q, group):
    return {"starter_id": q.id, "group_id": group.id, "project_id": group.id, "project_title": group.title,
        "question": q.question, "purpose": q.purpose, "project_text": group.content, "source_pages": list(group.source_pages),
        "evidence": deepcopy(q.evidence), "selection_reason": deepcopy(q.selection_reason),
        "warning_pages": q.selection_reason.get("attribution_warning_pages", [])}


def select_questions(db, applicant_id, session_id, profile_text, count=None, starter_ids=None):
    session_id = str(session_id)
    if count is not None and (type(count) is not int or not 1 <= count <= 30):
        raise PortfolioSelectionError("Question count must be between 1 and 30.")
    # Synchronize the copy with a replacement; the copy outlives deleted groups.
    _lock_applicant(db, applicant_id)
    row = _session(db, session_id)
    if row:
        return _check_selection(_context(row), applicant_id, count, starter_ids)
    previous = db.query(InterviewQuestion).filter(InterviewQuestion.interview_session_id == session_id).first()
    if previous:
        if previous.applicant_id != applicant_id:
            raise PortfolioSelectionError("Interview session owner mismatch.")
        if count is not None or starter_ids is not None:
            raise PortfolioSelectionError("Interview has already started.")
        starters = []
        size = 3
    else:
        candidates = pool_rows(db, applicant_id)
        if starter_ids is not None:
            ids = list(map(str, starter_ids))
            allowed = {q.id: (q, group) for q, group in candidates}
            if not 1 <= len(ids) <= 30 or len(ids) != len(set(ids)) or any(i not in allowed for i in ids):
                raise PortfolioSelectionError("Invalid starter selection for this applicant.")
            if count is not None and count != len(ids):
                raise PortfolioSelectionError("Starter count does not match selected IDs.")
            starters = [_starter(*allowed[i]) for i in ids]
            size = len(ids)
        elif candidates:
            size = count if count is not None else min(3, len(candidates))
            if size > len(candidates):
                raise PortfolioSelectionError("Requested question count exceeds the available pool.")
            starters = [_starter(q, group) for q, group in candidates[:size]]
        else:
            if count is not None:
                raise PortfolioSelectionError("Portfolio questions are not ready.")
            starters = []
            size = 3
    snapshot = {"technical_question_count": size, "profile_text": profile_text, "starters": starters}
    row = InterviewSession(user_id=applicant_id, external_session_id=session_id, portfolio_context=snapshot)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        winner = _session(db, session_id)
        if winner is None:
            raise
        context = _check_selection(_context(winner), applicant_id, size, [q["starter_id"] for q in starters])
        return context
    return _context(row)


def session_starters(db, context):
    return deepcopy(context.starters)


def assert_session_owner(db, applicant_id, session_id):
    row = _session(db, session_id)
    if row and row.user_id != applicant_id:
        raise PortfolioSelectionError("Interview session owner mismatch.")
    previous = db.query(InterviewQuestion).filter(InterviewQuestion.interview_session_id == str(session_id)).first()
    if previous and previous.applicant_id != applicant_id:
        raise PortfolioSelectionError("Interview session owner mismatch.")


def source_for_code(starters, code, include_text=False):
    match = re.fullmatch(r"S_(\d{2})_(\d{2})", code)
    if not match:
        return None
    index = int(match.group(1)) - 1
    if not 0 <= index < len(starters):
        return None
    return {k: deepcopy(v) for k, v in starters[index].items() if include_text or k != "project_text"}


def question_source_context(db, applicant_id, session_id, code):
    row = _session(db, session_id)
    if row is None:
        return None
    context = _check_selection(_context(row), applicant_id, None, None)
    return source_for_code(context.starters, code)


def evaluation_context(db, applicant_id, session_id):
    row = _session(db, session_id)
    if row is None:
        return {"portfolio_text": "", "question_sources": [], "status": "legacy_unpinned"}
    context = _check_selection(_context(row), applicant_id, None, None)
    questions = db.query(InterviewQuestion).filter(InterviewQuestion.interview_session_id == str(session_id),
        InterviewQuestion.applicant_id == applicant_id).order_by(InterviewQuestion.sequence.asc()).all()
    return {"portfolio_text": "", "question_sources": [{"sequence": q.sequence, "question": q.question, "code": q.question_code,
        "source": source_for_code(context.starters, q.question_code, include_text=True)} for q in questions if q.question_code.startswith("S_")],
        "status": "selected_project_snapshots" if context.starters else "no_portfolio_snapshot"}
