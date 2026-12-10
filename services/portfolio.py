"""Latest portfolio groups and starter questions; interview sources are snapshots."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import re
import uuid
from urllib.parse import quote

from sqlalchemy import text as sql_text
from sqlalchemy.exc import IntegrityError

from models.database import ApplicantProfile, ApplicantAnalysisState, InterviewQuestion, InterviewSession, PortfolioGroup, PortfolioStarterQuestion
from modules.portfolio_documents import document_from_text
from modules.portfolio_projects import build_projects
from modules.portfolio_starters import DirectStarterQuestionPipeline
from services.analysis_errors import analysis_stage
from modules.portfolio_selection import FLOW_VERSION, PortfolioQuestionPlanner, eligible_candidates
from modules.posting_focus import jd_topics, pick_interview_topics
from services import posting_interview


class PortfolioSelectionError(ValueError):
    pass


@dataclass(frozen=True)
class PortfolioAnalysis:
    group_ids: list[str]
    source_kind: str
    portfolio_text: str
    completed_result: dict | None = None


@dataclass(frozen=True)
class PortfolioInterviewContext:
    interview_session_id: str
    applicant_id: int
    technical_question_count: int
    profile_text: str
    starters: list[dict]
    flow_version: str | None = None
    selection: dict | None = None
    posting: dict | None = None

    @property
    def portfolio_question_number(self):
        return 3 if self.flow_version == FLOW_VERSION and self.starters else None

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


def _analysis(groups, completed_result=None):
    return PortfolioAnalysis([g.id for g in groups], "pdf" if any(g.file_key for g in groups) else "profile",
                             "\n\n".join(g.content for g in groups), deepcopy(completed_result))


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


def completed_analysis_result(snapshot):
    if snapshot.completed_result is None:
        return None
    result = deepcopy(snapshot.completed_result)
    # The extraction checkpoint is authoritative, including pre-field caches.
    result["portfolio_status"] = snapshot.portfolio_status
    result["portfolio_issue"] = snapshot.portfolio_issue
    return result


def analysis_portfolio_source(db, applicant_id):
    snapshot = db.query(ApplicantAnalysisState).filter(
        ApplicantAnalysisState.applicant_id == applicant_id).populate_existing().one_or_none()
    if snapshot is None:
        return None
    file_key = None
    if snapshot.portfolio_status == "pdf":
        if snapshot.document is None or snapshot.portfolio_file is None:
            raise PortfolioSelectionError("Analysis portfolio document is unavailable.")
        file_key = "s3://" + snapshot.portfolio_file["bucket"] + "/" + quote(snapshot.portfolio_file["key"], safe="/")
        if snapshot.portfolio_file.get("version_id") is not None:
            file_key += "?versionId=" + quote(snapshot.portfolio_file["version_id"], safe="")
    return {"version": (snapshot.submission_version, snapshot.input_sha256),
            "request_event_id": snapshot.request_event_id, "occurred_at": snapshot.request_occurred_at,
            "completed_result": completed_analysis_result(snapshot),
            "file_key": file_key, "document": deepcopy(snapshot.document)}


async def lock_analysis_source(db, applicant_id, version):
    await lock_applicant(db, applicant_id)
    current = await run_db_task(analysis_portfolio_source, db, applicant_id)
    if version != (current["version"] if current else None):
        raise PortfolioSelectionError("Submission changed during portfolio analysis.")
    return current


async def prepare_portfolio(db, applicant_id, request_event_id, profile_text, occurred_at,
                            *, expected_submission):
    """Analyze the AI-owned extraction checkpoint; never download in this step."""
    source = await run_db_task(analysis_portfolio_source, db, applicant_id)
    if source is None:
        raise PortfolioSelectionError("Analysis checkpoint is unavailable.")
    version = source["version"] if source else None
    if version != expected_submission:
        raise PortfolioSelectionError("Submission changed before portfolio analysis.")
    # Group identity belongs to the submission's first envelope, including retries
    # that have another transport event ID but the same immutable input.
    request_event_id, occurred_at = source["request_event_id"], source["occurred_at"]
    groups = await run_db_task(current_groups, db, applicant_id)
    file_key = source["file_key"]
    existing = _existing_result(groups, request_event_id, file_key, occurred_at)
    if existing:
        current = await lock_analysis_source(db, applicant_id, version)
        return _analysis(groups, current["completed_result"])
    if file_key:
        document = source["document"]
    else:
        document = document_from_text(profile_text, "profile")
        if len(groups) == 1 and groups[0].content == document["full_text"]:
            current = await lock_analysis_source(db, applicant_id, version)
            return _analysis(groups, current["completed_result"])
    projects = await asyncio.to_thread(build_projects, document)
    generator = DirectStarterQuestionPipeline()
    with analysis_stage("PORTFOLIO_ANALYSIS", "LLM_UNAVAILABLE"):
        generated = [await asyncio.to_thread(generator.forward, project) for project in projects]
    # No row lock is held while generating questions.
    # The caller owns commit/rollback; all replacements are in one savepoint.
    current = await lock_analysis_source(db, applicant_id, version)
    latest = await run_db_task(current_groups, db, applicant_id)
    if current["completed_result"] is not None:
        return _analysis(latest, current["completed_result"])
    existing = _existing_result(latest, request_event_id, file_key, occurred_at)
    if existing:
        return existing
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
    version = value.get("flow_version")
    mixed = version == FLOW_VERSION
    posting = value.get("posting")
    if (type(size) is not int or not 1 <= size <= 30
            or posting is not None and not isinstance(posting, dict)
            or version not in (None, FLOW_VERSION)
            or mixed and (size != 3 or len(value["starters"]) > 1)
            or not mixed and value["starters"] and len(value["starters"]) != size):
        raise PortfolioSelectionError("Interview portfolio snapshot is invalid.")
    return PortfolioInterviewContext(row.external_session_id, row.user_id, size, value.get("profile_text", ""),
        deepcopy(value["starters"]), version, deepcopy(value.get("selection")), deepcopy(posting))


def _check_selection(context, applicant_id, count, starter_ids):
    if context.applicant_id != applicant_id:
        raise PortfolioSelectionError("Interview session owner mismatch.")
    expected_count = len(context.starters) if context.flow_version == FLOW_VERSION else context.technical_question_count
    if (starter_ids is not None and list(map(str, starter_ids)) != context.starter_ids
            or count is not None and count != expected_count):
        raise PortfolioSelectionError("Interview selection is already frozen.")
    return context


def _starter(q, group):
    return {"starter_id": q.id, "group_id": group.id, "project_id": group.id, "project_title": group.title,
        "question": q.question, "purpose": q.purpose, "project_text": group.content, "source_pages": list(group.source_pages),
        "evidence": deepcopy(q.evidence), "selection_reason": deepcopy(q.selection_reason),
        "warning_pages": q.selection_reason.get("attribution_warning_pages", []),
        "source_kind": "pdf" if group.file_key else "profile", "kind": group.group_type}


def _interview_selection_input(db, applicant_id, session_id, count, starter_ids):
    row = _session(db, session_id)
    if row:
        return {"context": _check_selection(_context(row), applicant_id, count, starter_ids)}
    previous = db.query(InterviewQuestion).filter(InterviewQuestion.interview_session_id == str(session_id)).first()
    if previous:
        if previous.applicant_id != applicant_id:
            raise PortfolioSelectionError("Interview session owner mismatch.")
        if count is not None or starter_ids is not None:
            raise PortfolioSelectionError("Interview has already started.")
        return {"legacy": True}
    if count is not None and (type(count) is not int or count != 1):
        raise PortfolioSelectionError("A new interview selects exactly one portfolio question.")
    candidates = eligible_candidates([_starter(q, g) for q, g in pool_rows(db, applicant_id)])
    if starter_ids is not None:
        ids = list(map(str, starter_ids))
        if len(ids) != 1 or ids[0] not in {c["starter_id"] for c in candidates}:
            raise PortfolioSelectionError("Select one valid portfolio question for this applicant.")
        candidates = [c for c in candidates if c["starter_id"] == ids[0]]
    if count is not None and not candidates:
        raise PortfolioSelectionError("Portfolio questions are not ready.")
    return {"candidates": candidates}


def _posting_topics(posting, has_portfolio):
    # Technical slots that are not the portfolio question (number 3 when a starter exists).
    numbers = [1, 2] if has_portfolio else [1, 2, 3]
    if posting.source == posting_interview.POSTING_ANALYSIS:
        return pick_interview_topics(posting.focus, posting.sources, numbers, has_portfolio)
    if posting.source == posting_interview.JD_ANALYSIS:
        return jd_topics(posting.requirements, numbers)
    return []


async def prepare_interview_context(db, applicant_id, session_id, profile_text, *, role="", job="", count=None,
                                    starter_ids=None, posting_request: posting_interview.PostingRequest | None = None):
    """Read detached candidates, plan off-loop, then freeze under a short DB lock.

    The caller commits this snapshot before requesting the first interview question.
    A PDF replaced during selection does not mutate the captured source version.
    With a posting request, a new session also pins the posting input (② → ① → applicant);
    an existing snapshot is returned unchanged.
    """
    inputs = await run_db_task(_interview_selection_input, db, applicant_id, str(session_id), count, starter_ids)
    if "context" in inputs or inputs.get("legacy"):
        context = inputs.get("context") or await run_db_task(select_questions, db, applicant_id, session_id, profile_text)
        if posting_request is not None and posting_request.posting_public_id is not None and context.posting is None:
            posting_interview.log_not_pinned(session_id, applicant_id, posting_request.posting_public_id)
        return context
    posting = None
    if posting_request is not None:
        posting = await run_db_task(posting_interview.resolve_posting_input, db, applicant_id, posting_request)
    if posting is not None and posting.source == posting_interview.POSTING_ANALYSIS:
        # ② already ranked its projects by posting relevance; no selection model call.
        plan = {"starters": deepcopy(posting.starters), "selection": {
            "strategy": posting_interview.SELECTION_STRATEGY,
            "posting_public_id": posting.requested_posting_public_id,
            "candidate_ids": [s["starter_id"] for s in posting.starters]}}
        profile_text = posting.profile_text
    else:
        if posting is not None:
            role, job = posting.role or role, posting.job or job
        planner = PortfolioQuestionPlanner()
        plan = await asyncio.to_thread(planner.forward, inputs["candidates"], role=role, job=job)
        if starter_ids is not None:
            plan["selection"]["strategy"] = "explicit_selection"
    pinned = None
    if posting is not None:
        pinned = posting_interview.posting_snapshot(posting, _posting_topics(posting, bool(plan["starters"])))
    context = await run_db_task(select_questions, db, applicant_id, session_id, profile_text,
        count=count, starter_ids=starter_ids, planned_selection=plan, posting=pinned)
    if context.posting is not None:
        posting_interview.log_pinned(context.interview_session_id, applicant_id, context.posting)
    return context


def select_questions(db, applicant_id, session_id, profile_text, count=None, starter_ids=None, *, planned_selection=None,
                     posting=None):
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
        candidates = pool_rows(db, applicant_id) if planned_selection is None else []
        if planned_selection is not None:
            starters = deepcopy(planned_selection["starters"])
            if len(starters) > 1 or any(not c for c in starters):
                raise PortfolioSelectionError("Invalid planned portfolio selection.")
            size = 3
        elif starter_ids is not None:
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
    if planned_selection is not None and not previous:
        snapshot.update(flow_version=FLOW_VERSION, selection=deepcopy(planned_selection["selection"]))
    if posting is not None and not previous:
        snapshot["posting"] = deepcopy(posting)
    row = InterviewSession(user_id=applicant_id, external_session_id=session_id, portfolio_context=snapshot)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        winner = _session(db, session_id)
        if winner is None:
            raise
        # Concurrent automatic plans may differ; the first committed snapshot wins.
        context = _check_selection(_context(winner), applicant_id, count, starter_ids)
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


def source_for_code(starters, code, include_text=False, portfolio_question_number=None):
    match = re.fullmatch(r"S_(\d{2})_(\d{2})", code)
    if not match:
        return None
    number = int(match.group(1))
    followup = int(match.group(2))
    if portfolio_question_number is not None:
        if number != portfolio_question_number or followup > 3:
            return None
        index = 0
    else:
        if followup > 2:
            return None
        index = number - 1
    if not 0 <= index < len(starters):
        return None
    return {k: deepcopy(v) for k, v in starters[index].items() if include_text or k != "project_text"}


def question_source_context(db, applicant_id, session_id, code):
    row = _session(db, session_id)
    if row is None:
        return None
    context = _check_selection(_context(row), applicant_id, None, None)
    return source_for_code(context.starters, code, portfolio_question_number=context.portfolio_question_number)


def evaluation_context(db, applicant_id, session_id):
    row = _session(db, session_id)
    if row is None:
        return {"portfolio_text": "", "question_sources": [], "status": "legacy_unpinned"}
    context = _check_selection(_context(row), applicant_id, None, None)
    questions = db.query(InterviewQuestion).filter(InterviewQuestion.interview_session_id == str(session_id),
        InterviewQuestion.applicant_id == applicant_id).order_by(InterviewQuestion.sequence.asc()).all()
    return {"portfolio_text": "", "profile_text": context.profile_text, "question_sources": [{"sequence": q.sequence, "question": q.question, "code": q.question_code,
        "assessment_plan": (q.source_context if isinstance(q.source_context, dict) else {}).get("assessment_plan"),
        "source": source_for_code(context.starters, q.question_code, include_text=True,
            portfolio_question_number=context.portfolio_question_number)} for q in questions if q.question_code.startswith("S_")],
        "status": "selected_project_snapshots" if context.starters else "no_portfolio_snapshot"}
