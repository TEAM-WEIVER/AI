import asyncio
from copy import deepcopy
import logging
import uuid
from datetime import datetime, timezone
from typing import Iterable, get_args

import aio_pika
from sqlalchemy.orm import Session

from models.database import (
    ApplicantProfile,
    CompanyCulturefitEmbedding,
    CompanyEmbedding,
    InterviewQuestion,
    InterviewReport,
    InterviewTranscript,
    UserCulturefitEmbedding,
    UserEmbedding,
    UserSkillKeyword,
)
from models.extract import ExtractionCultureResult
from models.event_queue import (
    ApplicantAnalysisCompletedData,
    ApplicantAnalysisCompletedEvent,
    ApplicantAnalysisRequestedEvent,
    EventParser,
    EventType,
    InterviewQuestionGeneratedData,
    InterviewQuestionGeneratedEvent,
    InterviewQuestionRequestedEvent,
    InterviewReportCompletedData,
    InterviewReportCompletedEvent,
    InterviewReportRequestedEvent,
    InterviewTranscriptSaveRequestedEvent,
    InterviewTranscriptSavedData,
    InterviewTranscriptSavedEvent,
    JDAnalysisCompletedData,
    JDAnalysisCompletedEvent,
    JDAnalysisRequestedEvent,
    MatchResultItem,
    MatchingCompletedData,
    MatchingCompletedEvent,
    MatchingRequestedEvent,
    PostingAnalysisCompletedData,
    PostingAnalysisCompletedEvent,
    PostingAnalysisError,
    PostingAnalysisRequestedEvent,
    PostingJdAnalysisCompletedData,
    PostingJdAnalysisCompletedEvent,
    PostingJdAnalysisRequestedEvent,
)
from models.schemas import Essay, InterviewData, Turn
from modules.embedding import Embedding
from modules.evaluation import EvalModule
from modules.evaluation_state import (EvaluationIncompleteError, evaluation_fingerprint,
    is_complete_evaluation, require_complete_evaluation)
from modules.extract import InterviewExtractionModule, SkillKeywordExtractionModule
from modules.hardfilter import HardFilter
from modules.interview import (
    Interview as InterviewQuestionManager,
)
from modules.normalize import normalize
from modules.search import SoftMatch
from mq.producer import publish_event
from services.worker import calculate_culture_axis, calculate_culture_embedding, calculate_skill_embedding
from services.portfolio import prepare_portfolio, prepare_interview_context, session_starters, question_source_context, evaluation_context, assert_session_owner, run_db_task
from services.applicant_analysis import prepare_submission, complete_submission, submission_fingerprint, extract_submission_document
from services.analysis_errors import analysis_stage, failure_reason
from services import posting_analysis, posting_jd_analysis
from services.posting_interview import PostingRequest, assert_session_posting
from modules.portfolio_documents import document_from_text
from services.interview_evidence import assert_question_redelivery, prepare_live_evidence, generated_context


eval_service = EvalModule()
logger = logging.getLogger(__name__)


async def dispatch_event(raw_body: bytes, db: Session, channel: aio_pika.abc.AbstractChannel):
    try:
        event = EventParser.validate_json(raw_body)
    except Exception as exc:
        logger.warning(
            "Failed to parse event message. error_type=%s", type(exc).__name__,
        )
        raise

    try:
        match event.event_type:
            case EventType.JD_ANALYSIS_REQUESTED:
                await handle_jd_analysis(event, db, channel)
            case EventType.APPLICANT_ANALYSIS_REQUESTED:
                await handle_applicant_analysis(event, db, channel)
            case EventType.POSTING_JD_ANALYSIS_REQUESTED:
                await handle_posting_jd_analysis(event, db, channel)
            case EventType.POSTING_ANALYSIS_REQUESTED:
                await handle_posting_analysis(event, db, channel)
            case EventType.MATCHING_REQUESTED:
                await handle_matching(event, db, channel)
            case EventType.INTERVIEW_QUESTION_REQUESTED:
                await handle_interview_question(event, db, channel)
            case EventType.INTERVIEW_TRANSCRIPT_SAVE_REQUESTED:
                await handle_transcript_save(event, db, channel)
            case EventType.INTERVIEW_REPORT_REQUESTED:
                await handle_interview_report(event, db, channel)
            case _:
                print(f"[Dispatcher] Ignoring event type not consumed by AI: {event.event_type}")
    except Exception as exc:
        logger.error("Failed to handle event message. context=%s error_type=%s", _event_log_context(event), type(exc).__name__)
        raise


async def handle_jd_analysis(
    request_event: JDAnalysisRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    original_text = "\n".join(
        [
            data.detailed_job,
            data.job_description,
            data.requirements,
            data.qualifications,
            data.preferred_qualifications,
        ]
    )
    embedding = await asyncio.to_thread(
        Embedding.model.encode,
        original_text,
        convert_to_numpy=True,
    )

    jd_embedding = db.query(CompanyEmbedding).filter(
        CompanyEmbedding.jd_id == data.jd_id
    ).one_or_none()

    if jd_embedding is None:
        jd_embedding = CompanyEmbedding(jd_id=data.jd_id)
        db.add(jd_embedding)

    jd_embedding.company_id = data.company_id
    jd_embedding.company_name = None
    jd_embedding.title = data.title
    jd_embedding.original_text = original_text
    jd_embedding.embedding = embedding.tolist()
    jd_embedding.requirements = data.requirements

    culture_text = _company_culture_text(data.company_culture, data.work_style.model_dump())
    if culture_text.strip():
        culture_result = await asyncio.to_thread(
            InterviewExtractionModule.culture,
            question="이 회사의 조직문화와 일하는 방식을 Schwartz 가치관으로 분석해 주세요.",
            answer=culture_text,
        )
        culture_embedding = Embedding.schwartz_embedding(culture_result).tolist()
        culture_row = db.query(CompanyCulturefitEmbedding).filter(
            CompanyCulturefitEmbedding.company_id == data.company_id
        ).one_or_none()
        if culture_row is None:
            culture_row = CompanyCulturefitEmbedding(company_id=data.company_id)
            db.add(culture_row)
        culture_row.company_name = None
        culture_row.original_text = culture_text
        culture_row.embedding = culture_embedding

    db.commit()

    response_event = JDAnalysisCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.JD_ANALYSIS_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=JDAnalysisCompletedData(
            jd_id=data.jd_id,
            company_id=data.company_id,
            original_text=original_text,
            embedding=embedding.tolist(),
        ),
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


async def handle_applicant_analysis(
    request_event: ApplicantAnalysisRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    essays = [item.model_dump() for item in data.essay]
    awards = [item.model_dump() for item in data.awards]
    profile_text = _build_profile_text([item.model_dump() for item in data.educations],
        [item.model_dump() for item in data.experiences], list(data.certifications),
        essays, awards)
    checkpoint = await prepare_submission(db, request_event, profile_text, Embedding.model.encode)
    if checkpoint.obsolete:
        await run_db_task(db.rollback)
        return
    with analysis_stage("PROFILE_SAVE"):
        await run_db_task(db.commit)
    if checkpoint.completed_result is not None:
        result = ApplicantAnalysisCompletedData.model_validate(checkpoint.completed_result)
        await _publish_applicant_analysis(request_event, result, channel)
        return

    with analysis_stage("PORTFOLIO_ANALYSIS"):
        analysis = await prepare_portfolio(db, data.applicant_id, request_event.event_id,
            profile_text, request_event.occurred_at,
            expected_submission=(data.submission_version, submission_fingerprint(request_event)))
    if analysis.completed_result is not None:
        await run_db_task(db.rollback)
        result = ApplicantAnalysisCompletedData.model_validate(analysis.completed_result)
        await _publish_applicant_analysis(request_event, result, channel)
        return

    turns = _document_turns(essays, awards, profile_text)
    if analysis.source_kind!="profile":
        turns.append(_portfolio_turn(analysis.portfolio_text))
        profile_text = f"{profile_text}\n\n{analysis.portfolio_text}"
    user_provided_tags, skill_tags = await _extract_and_store_skill_tags(db, data.applicant_id, turns)

    result_data = dict(applicant_id=data.applicant_id, submission_version=data.submission_version,
        outcome="SUCCEEDED", error=None, skill_tags=skill_tags or user_provided_tags, job="DEVELOPER", role=_infer_role(profile_text))
    saved_result = await run_db_task(complete_submission, db, request_event, result_data)
    result = ApplicantAnalysisCompletedData.model_validate(saved_result)
    await run_db_task(db.commit)
    await _publish_applicant_analysis(request_event, result, channel)


async def handle_posting_jd_analysis(
    request_event: PostingJdAnalysisRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    with analysis_stage("JD_ANALYSIS"):
        found = await run_db_task(posting_jd_analysis.find_result, db, request_event)
        if found.obsolete:
            await run_db_task(db.rollback)
            logger.info("Dropped an older posting edit. context=%s", _event_log_context(request_event))
            return
        result = found.completed_result
        # Commit a replay's ordering point; otherwise end the lookup before the slow model call.
        await run_db_task(db.commit if result is not None else db.rollback)
        if result is None:
            analysis, version = await asyncio.to_thread(posting_jd_analysis.analyze_posting, request_event.data)
            result = await run_db_task(posting_jd_analysis.save_result, db, request_event, analysis, version)
            if result is None:
                await run_db_task(db.rollback)
                logger.info("Dropped an older posting edit. context=%s", _event_log_context(request_event))
                return
            await run_db_task(db.commit)
    await _publish_posting_jd_analysis(request_event, PostingJdAnalysisCompletedData.model_validate(result), channel)


async def handle_posting_analysis(
    request_event: PostingAnalysisRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    from modules.posting_focus import interview_focus, rank_projects
    from modules.requirement_coverage import build_units
    data = request_event.data
    # 1. A stored answer for this submission is replayed; an older submission is dropped.
    with analysis_stage("PROFILE_SAVE"):
        found = await run_db_task(posting_analysis.find_stored, db, request_event)
        await run_db_task(db.rollback)  # resolve_jd needs no open transaction.
    if found.obsolete:
        logger.info("Dropped an older posting submission. context=%s", _event_log_context(request_event))
        return
    if found.completed_result is not None:
        await _publish_posting_analysis(
            request_event, PostingAnalysisCompletedData.model_validate(found.completed_result), channel)
        return

    # 2. The ① JD analysis for this request's posting text (stored or analyzed now).
    jd = await posting_analysis.resolve_jd(db, request_event)
    # 3. Portfolio PDF text. A file problem falls back to the resume and essay.
    status, document, issue = await extract_submission_document(request_event)
    # 4. Documents as numbered units for the judge.
    essays = [item.model_dump() for item in data.essay]
    awards = [item.model_dump() for item in data.awards]
    profile_text = _build_profile_text([item.model_dump() for item in data.educations],
        [item.model_dump() for item in data.experiences], list(data.certifications), essays, awards)
    units, truncated = build_units(data, document)
    # 5. Requirement coverage, only for a posting with requirements.
    if jd["jd_status"] == "OK" and jd["requirements"]:
        with analysis_stage("ANALYSIS"):
            coverage, judge_version = await asyncio.to_thread(
                posting_analysis.judge_coverage, jd["requirements"], units)
    else:
        coverage, judge_version = [], "skipped"
    # 6. Portfolio projects with one starter question each.
    with analysis_stage("PORTFOLIO_ANALYSIS"):
        source = document or document_from_text(profile_text, "profile")
        projects = await asyncio.to_thread(posting_analysis.generate_portfolio_projects, source)
    # 7. Document skill tags, stored on the posting row only.
    turns = _document_turns(essays, awards, profile_text)
    portfolio_text = "\n\n".join(p["content"] for p in projects)
    if status == "pdf" and portfolio_text:
        turns.append(_portfolio_turn(portfolio_text))
    user_provided_tags, skill_tags = await _extract_skill_tags(turns)
    skill_tags = skill_tags or user_provided_tags
    # 8. Interview topics and project order.
    focus = interview_focus(coverage, jd["tech_stack"], user_provided_tags)
    projects = rank_projects(projects, coverage, jd["tech_stack"], units)
    # 9. Store, then commit before replying.
    record = posting_analysis.analysis_record(
        request_event, jd=jd, units_truncated=truncated, coverage=coverage, judge_version=judge_version,
        focus=focus, projects=projects, skill_tags=skill_tags, portfolio_status=status, portfolio_issue=issue,
        profile_text=profile_text)
    with analysis_stage("PROFILE_SAVE"):
        result = await run_db_task(posting_analysis.save_analysis, db, request_event, record)
        if result is None:
            await run_db_task(db.rollback)
            logger.info("Dropped an older posting submission. context=%s", _event_log_context(request_event))
            return
        await run_db_task(db.commit)
    # 10. Reply.
    await _publish_posting_analysis(request_event, PostingAnalysisCompletedData.model_validate(result), channel)


async def _publish_posting_analysis(request_event, result, channel):
    response_event = PostingAnalysisCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.POSTING_ANALYSIS_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=result,
    )
    await publish_event(channel, response_event, routing_key=_routing_key(EventType.POSTING_ANALYSIS_COMPLETED))


_POSTING_FAILURE_STAGES = get_args(PostingAnalysisError.model_fields["stage"].annotation)
_POSTING_FAILURE_CODES = get_args(PostingAnalysisError.model_fields["code"].annotation)


async def _publish_posting_jd_analysis(request_event, result, channel):
    response_event = PostingJdAnalysisCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.POSTING_JD_ANALYSIS_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=result,
    )
    await publish_event(channel, response_event, routing_key=_routing_key(EventType.POSTING_JD_ANALYSIS_COMPLETED))


async def publish_analysis_failure(raw_body, error, channel):
    """Tell Spring an applicant or posting analysis failed for good. Other events and unreadable bodies get no result."""
    try:
        request_event = EventParser.validate_json(raw_body)
    except Exception:
        return
    if request_event.event_type == EventType.POSTING_JD_ANALYSIS_REQUESTED:
        _, code = failure_reason(error)
        result = PostingJdAnalysisCompletedData(
            applicant_id=request_event.data.applicant_id, posting_public_id=request_event.data.posting_public_id,
            outcome="FAILED", error={"stage": "JD_ANALYSIS",
                                     "code": code if code in ("LLM_UNAVAILABLE", "DB_ERROR") else "INTERNAL"})
        await _publish_posting_jd_analysis(request_event, result, channel)
        return
    if request_event.event_type == EventType.POSTING_ANALYSIS_REQUESTED:
        stage, code = failure_reason(error)
        result = PostingAnalysisCompletedData(
            applicant_id=request_event.data.applicant_id, posting_public_id=request_event.data.posting_public_id,
            submission_version=request_event.data.submission_version, outcome="FAILED",
            error={"stage": stage if stage in _POSTING_FAILURE_STAGES else "ANALYSIS",
                   "code": code if code in _POSTING_FAILURE_CODES else "INTERNAL"})
        await _publish_posting_analysis(request_event, result, channel)
        return
    if request_event.event_type != EventType.APPLICANT_ANALYSIS_REQUESTED:
        return
    stage, code = failure_reason(error)
    result = ApplicantAnalysisCompletedData(
        applicant_id=request_event.data.applicant_id, submission_version=request_event.data.submission_version,
        outcome="FAILED", error={"stage": stage, "code": code})
    await _publish_applicant_analysis(request_event, result, channel)


async def _publish_applicant_analysis(request_event, result, channel):
    response_event = ApplicantAnalysisCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.APPLICANT_ANALYSIS_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=result,
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


async def handle_matching(
    request_event: MatchingRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    jd_embedding = db.query(CompanyEmbedding).filter(
        CompanyEmbedding.jd_id == data.jd_id
    ).one_or_none()
    if jd_embedding is None:
        raise RuntimeError(f"JD analysis is not ready. jd_id={data.jd_id}")

    matcher = SoftMatch(
        company_id=data.company_id,
        RV=jd_embedding,
        jd_skills=data.required_skills,
        db=db,
    )
    keyword_results = matcher.keyword_skill_fit()
    vector_results = matcher.vector_skill_fit()
    rrf_results = matcher.reciprocal_rank_fusion(
        [keyword_results, keyword_results, keyword_results, keyword_results, vector_results]
    )
    skillfit_top_ids = [user_id for user_id, _ in rrf_results]
    skillfit_scores = dict(rrf_results)
    culturefit_scores = matcher.vector_culture_fit(skillfit_top_ids) or {}
    softmatch_scores = matcher.calculate_final_ranking(skillfit_scores, culturefit_scores)

    hard_filter = HardFilter(softmatch_scores, data.requirements, db)
    final_scores = hard_filter.run()

    matches = [
        MatchResultItem(
            applicant_id=candidate["user_id"],
            skill_score=skillfit_scores.get(candidate["user_id"], 0.0),
            culture_score=culturefit_scores.get(candidate["user_id"], 0.0),
            final_score=candidate["score"],
            reason=candidate["reason"],
        )
        for candidate in final_scores
    ]

    response_event = MatchingCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.MATCHING_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=MatchingCompletedData(
            jd_id=data.jd_id,
            matches=matches,
        ),
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


async def handle_interview_question(
    request_event: InterviewQuestionRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    assert_session_owner(db,data.applicant_id,data.interview_session_id)
    assert_session_posting(db, data.interview_session_id, _posting_id(data))
    session_id = str(data.interview_session_id)
    saved_question = db.query(InterviewQuestion).filter(
        InterviewQuestion.interview_session_id == session_id,
        InterviewQuestion.sequence == data.sequence,
    ).one_or_none()
    if saved_question is not None and saved_question.applicant_id!=data.applicant_id:
        raise ValueError("Interview session owner mismatch.")
    if saved_question is not None:
        assert_question_redelivery(saved_question, data)

    if saved_question is None:
        next_code, question, source_context = await _generate_interview_question(request_event, db)
        saved_question = InterviewQuestion(
            interview_session_id=session_id,
            applicant_id=data.applicant_id,
            sequence=data.sequence,
            question_code=next_code,
            question=question,
            request_event_id=request_event.event_id,
            source_context=source_context,
        )
        db.add(saved_question)
        db.commit()

    response_event = InterviewQuestionGeneratedEvent(
        event_id=_new_event_id(),
        event_type=EventType.INTERVIEW_QUESTION_GENERATED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=InterviewQuestionGeneratedData(
            applicant_id=saved_question.applicant_id,
            interview_session_id=saved_question.interview_session_id,
            next_question_code=saved_question.question_code,
            sequence=saved_question.sequence,
            question=saved_question.question,
        ),
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


async def handle_transcript_save(
    request_event: InterviewTranscriptSaveRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    assert_session_owner(db,data.applicant_id,data.interview_session_id)
    transcript = db.query(InterviewTranscript).filter(
        InterviewTranscript.interview_session_id == data.interview_session_id
    ).one_or_none()
    if transcript is not None and transcript.applicant_id!=data.applicant_id:
        raise ValueError("Interview session owner mismatch.")
    profile = _get_profile_or_retry(db, data.applicant_id)
    skill_interview = _to_interview_data(data.skill_interview.turns)
    culture_interview = _to_interview_data(data.culture_interview.turns)
    unchanged = (transcript is not None
        and transcript.skill_interview == skill_interview.model_dump()
        and transcript.culture_interview == culture_interview.model_dump()
        and isinstance(getattr(transcript, "culture_result", None), dict))
    if not unchanged:
        if transcript is not None:
            _assert_transcript_editable(db, transcript, skill_interview, culture_interview)
        essays = _essay_models(profile.essays)
        skill_task = asyncio.to_thread(calculate_skill_embedding,
            _experience_text(profile.experiences), essays, skill_interview)
        culture_task = calculate_culture_embedding(culture_interview)
        (skill_text, skill_vector), (culture_text, culture_vector, culture_result) = await asyncio.gather(
            skill_task, culture_task)
        if transcript is None:
            transcript = InterviewTranscript(interview_session_id=data.interview_session_id,
                applicant_id=data.applicant_id)
            db.add(transcript)
        else:
            # Serialize the final write with report commits; never hold this
            # lock while embedding or culture model calls are running.
            await run_db_task(_lock_transcript_for_save, db, transcript,
                skill_interview, culture_interview)
        transcript.skill_interview = skill_interview.model_dump()
        transcript.culture_interview = culture_interview.model_dump()
        transcript.culture_result = culture_result.model_dump()
        transcript.evaluation_progress = None
        _upsert_user_embedding_record(db=db, user_id=data.applicant_id,
            user_name=profile.applicant_name, original_text=skill_text, embedding=skill_vector, category="skill")
        _upsert_user_culture_record(db=db, user_id=data.applicant_id,
            user_name=profile.applicant_name, original_text=culture_text, embedding=culture_vector)
        db.commit()

    response_event = InterviewTranscriptSavedEvent(
        event_id=_new_event_id(),
        event_type=EventType.INTERVIEW_TRANSCRIPT_SAVED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=InterviewTranscriptSavedData(
            applicant_id=data.applicant_id,
            interview_session_id=data.interview_session_id,
            saved=True,
        ),
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


async def handle_interview_report(
    request_event: InterviewReportRequestedEvent,
    db: Session,
    channel: aio_pika.abc.AbstractChannel,
):
    data = request_event.data
    assert_session_owner(db,data.applicant_id,data.interview_session_id)
    assert_session_posting(db, data.interview_session_id, _posting_id(data))
    transcript = db.query(InterviewTranscript).filter(
        InterviewTranscript.interview_session_id == data.interview_session_id
    ).one_or_none()
    if transcript is None:
        raise RuntimeError(
            f"Transcript is not ready. interview_session_id={data.interview_session_id}"
        )
    if transcript.applicant_id!=data.applicant_id:
        raise ValueError("Interview session owner mismatch.")

    existing_report = db.query(InterviewReport).filter(
        InterviewReport.interview_session_id == data.interview_session_id
    ).one_or_none()
    if existing_report is not None and existing_report.applicant_id!=data.applicant_id:
        raise ValueError("Interview session owner mismatch.")

    skill_interview = _to_interview_data_from_dict(transcript.skill_interview)
    culture_input = deepcopy(getattr(transcript, "culture_interview", None))
    expected_turns = len(skill_interview.turns)
    if existing_report is None or not is_complete_evaluation(existing_report.evaluation, expected_turns):
        profile = _get_profile_or_retry(db, data.applicant_id)
        reference = evaluation_context(db, data.applicant_id, data.interview_session_id)
        fingerprint = evaluation_fingerprint(skill_interview, reference["portfolio_text"],
            reference["question_sources"], reference.get("profile_text", ""))
        checkpoint = getattr(transcript, "evaluation_progress", None)
        if not isinstance(checkpoint, dict) or checkpoint.get("input_sha256") != fingerprint:
            checkpoint = None
        if checkpoint and all(isinstance(checkpoint.get(key), list)
                and all(isinstance(tag, str) for tag in checkpoint[key])
                for key in ("user_provided_tags", "skill_tags")):
            user_provided_tags, skill_tags = checkpoint["user_provided_tags"], checkpoint["skill_tags"]
        else:
            user_provided_tags, skill_tags = await _extract_and_store_skill_tags(db, data.applicant_id, skill_interview.turns)
        evaluation_report = await eval_service.run(skill_interview,
            portfolio_context=reference["portfolio_text"], question_contexts=reference["question_sources"],
            profile_context=reference.get("profile_text", ""), checkpoint=checkpoint)
        evaluation = evaluation_report.model_dump()
        await run_db_task(_lock_evaluation_input, db, transcript, skill_interview, culture_input)
        # A complete technical result is also a durable checkpoint.
        # Culture model failure must not repeat successful paid evaluations.
        transcript.evaluation_progress = {"input_sha256": fingerprint, "report": evaluation,
            "user_provided_tags": user_provided_tags, "skill_tags": skill_tags}
        db.commit()
        if not is_complete_evaluation(evaluation, expected_turns):
            raise EvaluationIncompleteError()
        snapshot = deepcopy(reference)
        snapshot.pop("portfolio_text", None)
        snapshot.pop("profile_text", None)
        snapshot["evaluation_input_sha256"] = fingerprint
        for item in snapshot["question_sources"]:
            if item.get("source"):
                item["source"].pop("project_text", None)
        applicant_name = profile.applicant_name
    else:
        evaluation = existing_report.evaluation
        applicant_name = existing_report.applicant_name

    require_complete_evaluation(evaluation, expected_turns)
    frozen_culture = getattr(existing_report, "culture_result", None)
    if isinstance(frozen_culture, dict):
        culture_result = ExtractionCultureResult.model_validate(frozen_culture)
    else:
        culture_result = await _culture_result_for_report(db=db, applicant_id=data.applicant_id,
            transcript=transcript, applicant_name=applicant_name)
    await run_db_task(_lock_evaluation_input, db, transcript, skill_interview, culture_input)
    # Another worker may have completed this report while model calls ran.
    saved_report = db.query(InterviewReport).filter(
        InterviewReport.interview_session_id == data.interview_session_id
    ).one_or_none()
    if saved_report is not None:
        db.refresh(saved_report)
        if saved_report.applicant_id != data.applicant_id:
            raise ValueError("Interview session owner mismatch.")
    if saved_report is None or not is_complete_evaluation(saved_report.evaluation, expected_turns):
        if saved_report is None:
            saved_report = InterviewReport(interview_session_id=data.interview_session_id,
                applicant_id=data.applicant_id, request_event_id=request_event.event_id)
            db.add(saved_report)
        saved_report.applicant_name = applicant_name
        saved_report.skill_tags = skill_tags
        saved_report.user_provided_tags = user_provided_tags
        saved_report.evaluation = evaluation
        saved_report.context_snapshot = snapshot
    existing_report = saved_report
    if isinstance(getattr(existing_report, "culture_result", None), dict):
        culture_result = ExtractionCultureResult.model_validate(existing_report.culture_result)
    else:
        existing_report.culture_result = culture_result.model_dump()
    transcript.culture_result = culture_result.model_dump()
    transcript.evaluation_progress = None
    db.commit()

    culture_axis = calculate_culture_axis(culture_result)

    response_event = InterviewReportCompletedEvent(
        event_id=_new_event_id(),
        event_type=EventType.INTERVIEW_REPORT_COMPLETED,
        correlation_id=request_event.event_id,
        occurred_at=_now(),
        data=InterviewReportCompletedData(
            applicant_id=existing_report.applicant_id,
            interview_session_id=existing_report.interview_session_id,
            applicant_name=existing_report.applicant_name or "",
            skill_tags=existing_report.skill_tags,
            user_provided_tags=existing_report.user_provided_tags,
            evaluation=existing_report.evaluation,
            extracted_culturefit=culture_result,
            culture_axis=culture_axis,
        ),
    )
    await publish_event(channel, response_event, routing_key=_routing_key(response_event.event_type))


def _lock_transcript(db, transcript):
    db.connection().exec_driver_sql("SET LOCAL lock_timeout = '5s'")
    db.refresh(transcript, with_for_update=True)


def _lock_transcript_for_save(db, transcript, skill_interview, culture_interview):
    _lock_transcript(db, transcript)
    _assert_transcript_editable(db, transcript, skill_interview, culture_interview)


def _lock_evaluation_input(db, transcript, skill_interview, culture_input):
    """Keep input validation and result commit inside the same short row lock."""
    _lock_transcript(db, transcript)
    current = _to_interview_data_from_dict(transcript.skill_interview)
    if (current.model_dump() != skill_interview.model_dump()
            or getattr(transcript, "culture_interview", None) != culture_input):
        raise RuntimeError("Interview transcript changed during evaluation.")


def _assert_transcript_editable(db, transcript, skill_interview, culture_interview):
    if (transcript.skill_interview == skill_interview.model_dump()
            and transcript.culture_interview == culture_interview.model_dump()):
        return
    report = db.query(InterviewReport).filter(
        InterviewReport.interview_session_id == transcript.interview_session_id
    ).one_or_none()
    if report is not None:
        db.refresh(report)
    # A persisted report pins its transcript even when its evaluation format
    # is no longer supported and must be regenerated from the original input.
    if report is not None:
        raise ValueError("Completed interview transcript cannot be changed.")


def _new_event_id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _routing_key(event_type: EventType) -> str:
    return event_type.value.lower().replace("_", ".")


def _event_log_context(event) -> dict[str, object]:
    data = getattr(event, "data", None)
    context = {
        "event_type": getattr(event, "event_type", None),
        "event_id": getattr(event, "event_id", None),
        "correlation_id": getattr(event, "correlation_id", None),
    }

    for field_name in (
        "applicant_id",
        "submission_version",
        "posting_public_id",
        "jd_id",
        "company_id",
        "interview_session_id",
        "sequence",
    ):
        value = getattr(data, field_name, None)
        if value is not None:
            context[field_name] = value

    return context


def _get_profile_or_retry(db: Session, applicant_id: int) -> ApplicantProfile:
    profile = db.query(ApplicantProfile).filter(
        ApplicantProfile.applicant_id == applicant_id
    ).one_or_none()
    if profile is None:
        raise RuntimeError(f"Applicant profile is not synced. applicant_id={applicant_id}")
    return profile


def _education_text(educations: list[dict]) -> str:
    return "\n".join(
        " ".join(
            str(value)
            for value in [
                item.get("text"),
                item.get("education_level"),
                item.get("school_name"),
                item.get("major"),
                item.get("graduation_status"),
            ]
            if value
        )
        for item in educations
    )


def _experience_text(experiences: list[dict]) -> str:
    return "\n".join(
        " ".join(
            str(value)
            for value in [
                item.get("text"),
                item.get("experience_name"),
                item.get("position_title"),
                item.get("employment_type"),
                item.get("start_date"),
                item.get("end_date"),
                item.get("responsibilities"),
            ]
            if value
        )
        for item in experiences
    )


def _essay_text(essays: list[dict]) -> str:
    return "\n".join(
        f"Q: {item.get('question', '')}\nA: {item.get('answer', '')}"
        for item in essays
    )


def _award_text(awards: list[dict]) -> str:
    return "\n".join(" | ".join(str(item[key]) for key in ("award_name", "issuer", "award_date")
        if item.get(key)) for item in awards)


def _build_profile_text(
    educations: list[dict],
    experiences: list[dict],
    certifications: list[str],
    essays: list[dict],
    awards: list[dict] | None = None,
) -> str:
    return "\n\n".join(
        part
        for part in [
            _education_text(educations),
            _experience_text(experiences),
            ", ".join(certifications),
            _essay_text(essays),
            _award_text(awards or []),
        ]
        if part
    )


def _profile_text(profile: ApplicantProfile) -> str:
    return _build_profile_text(
        profile.educations or [],
        profile.experiences or [],
        profile.certifications or [],
        profile.essays or [],
        getattr(profile, "awards", None) or [],
    )


def _company_culture_text(company_culture: str, work_style: dict) -> str:
    work_style_text = "\n".join(f"{key}: {value}" for key, value in work_style.items() if value)
    return "\n".join(part for part in [company_culture, work_style_text] if part)


def _upsert_user_embedding_record(
    db: Session,
    user_id: int,
    user_name: str | None,
    original_text: str,
    embedding: list[float],
    category: str,
):
    row = db.query(UserEmbedding).filter(
        UserEmbedding.user_id == user_id,
        UserEmbedding.category == category,
    ).first()
    if row is None:
        row = UserEmbedding(user_id=user_id, category=category)
        db.add(row)

    row.user_name = user_name
    row.original_text = original_text
    row.embedding = embedding
    row.category = category


def _upsert_user_culture_record(
    db: Session,
    user_id: int,
    user_name: str | None,
    original_text: str,
    embedding: list[float],
):
    row = db.query(UserCulturefitEmbedding).filter(
        UserCulturefitEmbedding.user_id == user_id
    ).first()
    if row is None:
        row = UserCulturefitEmbedding(user_id=user_id)
        db.add(row)

    row.user_name = user_name
    row.original_text = original_text
    row.embedding = embedding


def _essay_turns(essays: list[dict], fallback_text: str | None = None) -> list[Turn]:
    turns = [
        Turn(question=item.get("question", ""), answer=item.get("answer", ""))
        for item in essays
        if item.get("question") or item.get("answer")
    ]
    if not turns and fallback_text:
        turns.append(Turn(question="지원자 프로필을 요약해 주세요.", answer=fallback_text))
    return turns


def _document_turns(essays: list[dict], awards: list[dict], profile_text: str) -> list[Turn]:
    """Skill extraction turns for the essays (or the profile text), with the awards in the first turn."""
    turns = _essay_turns(essays, fallback_text=profile_text)
    if awards and any(item.get("question") or item.get("answer") for item in essays):
        # Include awards in the existing extraction call, without another call.
        turns[0] = Turn(question=turns[0].question,
            answer=f"{turns[0].answer}\n\n[수상 이력]\n{_award_text(awards)}")
    return turns


def _portfolio_turn(portfolio_text: str) -> Turn:
    return Turn(question="포트폴리오에 기재된 프로젝트 경험과 직접 사용한 기술은 무엇인가요?", answer=portfolio_text)


def _essay_models(essays: list[dict]) -> list[Essay]:
    return [
        Essay(question=item.get("question", ""), answer=item.get("answer", ""))
        for item in essays
        if item.get("question") or item.get("answer")
    ]


def _to_interview_data(turns: Iterable) -> InterviewData:
    return InterviewData(
        turns=[
            Turn(question=turn.question, answer=turn.answer)
            for turn in turns
        ]
    )


def _to_interview_data_from_dict(data: dict) -> InterviewData:
    return InterviewData(
        turns=[
            Turn(question=turn.get("question", ""), answer=turn.get("answer", ""))
            for turn in data.get("turns", [])
        ]
    )


async def _culture_result_for_report(
    db: Session,
    applicant_id: int,
    transcript: InterviewTranscript,
    applicant_name: str | None,
) -> ExtractionCultureResult:
    cached = getattr(transcript, "culture_result", None)
    if isinstance(cached, dict):
        return ExtractionCultureResult.model_validate(cached)
    # Legacy transcripts must be analyzed from this session's answers. Reading
    # another session must not overwrite the user's latest matching embedding.
    culture_interview = _to_interview_data_from_dict(transcript.culture_interview)
    _text, _vector, culture_result = await calculate_culture_embedding(culture_interview)
    return culture_result



def _culture_result_from_embedding(embedding: Iterable[float]) -> ExtractionCultureResult:
    values = [float(value) for value in embedding]
    if len(values) != 10:
        raise RuntimeError(f"Invalid culturefit embedding size. expected=10 actual={len(values)}")

    return ExtractionCultureResult(
        자기방향=values[0],
        자극=values[1],
        쾌락=values[2],
        성취=values[3],
        권력=values[4],
        안전=values[5],
        순응=values[6],
        전통=values[7],
        호의=values[8],
        보편주의=values[9],
    )


async def _extract_and_store_skill_tags(
    db: Session,
    user_id: int,
    turns: Iterable[Turn],
) -> tuple[list[str], list[str]]:
    user_provided_tags, skill_tags = await _extract_skill_tags(turns)
    _upsert_skill_tags(db, user_id, skill_tags)
    return user_provided_tags, skill_tags


async def _extract_skill_tags(turns: Iterable[Turn]) -> tuple[list[str], list[str]]:
    """(canonical tags, searchable index tags) from the turns, deduplicated. One model call per turn."""
    user_provided_tags: list[str] = []
    skill_tags: list[str] = []

    for turn in turns:
        with analysis_stage("ANALYSIS", "LLM_UNAVAILABLE"):
            keywords = await asyncio.to_thread(
                SkillKeywordExtractionModule.forward,
                question=turn.question,
                answer=turn.answer,
            )
        canonical_tags, searchable_index_tags = normalize.IT_skills(keywords)
        user_provided_tags.extend(canonical_tags)
        skill_tags.extend(searchable_index_tags)

    return _dedupe(user_provided_tags), _dedupe(skill_tags)


def _upsert_skill_tags(db: Session, user_id: int, skill_tags: list[str]):
    if not skill_tags:
        return

    # 대소문자만 다른 태그(예전 표기 Javascript 등)는 같은 태그로 보고 다시 넣지 않는다.
    seen = {
        tag.lower()
        for (tag,) in db.query(UserSkillKeyword.skill_tag)
        .filter(UserSkillKeyword.user_id == user_id)
        .all()
    }
    new_rows = []
    for tag in skill_tags:
        if tag.lower() not in seen:
            seen.add(tag.lower())
            new_rows.append(UserSkillKeyword(user_id=user_id, skill_tag=tag))
    db.add_all(new_rows)


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _infer_role(profile_text: str | None) -> str:
    text = (profile_text or "").lower()
    if "backend" in text or "spring" in text or "java" in text or "백엔드" in text:
        return "BACKEND"
    if "frontend" in text or "react" in text or "프론트" in text:
        return "FRONTEND"
    if "data" in text or "데이터" in text or "machine learning" in text:
        return "DATA"
    return "UNKNOWN"


async def _generate_interview_question(
    request_event: InterviewQuestionRequestedEvent,
    db: Session,
) -> tuple[str, str, dict]:
    data = request_event.data
    session_id = str(data.interview_session_id)
    profile = _get_profile_or_retry(db, data.applicant_id)
    essays = _essay_text(profile.essays) or _profile_text(profile)
    context=await prepare_interview_context(db,data.applicant_id,session_id,essays,role=data.role,job=data.job,
        posting_request=PostingRequest(_posting_id(data)))
    # Release the snapshot lock before planning/generating the first live question.
    # If generation fails, a retry still reuses the same selected project.
    await run_db_task(db.commit)
    starters=session_starters(db,context)
    essays=context.profile_text
    posting = context.posting or {}
    asked_questions = _asked_interview_questions(db, session_id, data.sequence)
    live = await run_db_task(prepare_live_evidence, db, data)
    question_manager = InterviewQuestionManager(
        db=db,
        session_id=0,
        job=posting.get("job") or data.job,
        essays=essays,
        role=posting.get("role") or data.role,
        name=data.applicant_name,
        user_id=data.applicant_id,
        technical_question_count=context.technical_question_count,
        starter_questions=starters,
        portfolio_question_number=context.portfolio_question_number,
        assessment_plans=live["plans"], evidence_context=live["evidence_context"],
        evidence_schema=live["evidence_schema"],
        posting_topics=posting.get("topics"),
    )
    next_code, question = await question_manager.generate_next_question(
        data.last_question_code,
        data.last_interview,
        interview_history=live["history"],
        asked_questions=asked_questions,
    )
    metadata = generated_context(question_source_context(db, data.applicant_id, session_id, next_code),
        question_manager.assessment_plans.get(next_code), live, question_manager.evidence_observations, data)
    return next_code, question, metadata


def _posting_id(data) -> str | None:
    return str(data.posting_public_id) if data.posting_public_id else None


def _asked_interview_questions(db: Session, session_id: str, before_sequence: int) -> str:
    questions = (
        db.query(InterviewQuestion)
        .filter(
            InterviewQuestion.interview_session_id == session_id,
            InterviewQuestion.sequence < before_sequence,
        )
        .order_by(InterviewQuestion.sequence.asc())
        .all()
    )
    return "\n".join(
        f"{question.sequence}. [{question.question_code}] {question.question}"
        for question in questions
    )
