"""Live question/answer binding stored with the next question's JSONB context."""
import hashlib

from models.assessment import ObservationBatch
from models.database import InterviewQuestion
from modules.evidence import build_ledger, dump, validate_observations
from modules.portfolio_context import ensure_context_budget


def request_sha256(data):
    last = getattr(data, "last_interview", None)
    payload = {"sequence": data.sequence, "applicant_id": data.applicant_id,
        "last_question_code": data.last_question_code, "job": data.job, "role": data.role,
        "question": getattr(last, "question", None), "answer": getattr(last, "answer", None)}
    posting = getattr(data, "posting_public_id", None)
    if posting is not None:  # a request without a posting keeps its pre-③ digest
        payload["posting_public_id"] = str(posting)
    return hashlib.sha256(dump(payload).encode()).hexdigest()


def assert_question_redelivery(saved, data):
    context = saved.source_context if isinstance(saved.source_context, dict) else {}
    digest = context.get("request_sha256")
    if digest is not None and digest != request_sha256(data):
        raise ValueError("Question request conflicts with its saved sequence.")


def prepare_live_evidence(db, data):
    if type(data.sequence) is not int or data.sequence < 1:
        raise ValueError("Interview sequence must be positive.")
    rows = db.query(InterviewQuestion).filter(
        InterviewQuestion.interview_session_id == str(data.interview_session_id),
        InterviewQuestion.sequence < data.sequence).order_by(InterviewQuestion.sequence.asc()).all()
    completed, plans, batches = {}, {}, []
    for row in rows:
        if row.applicant_id != data.applicant_id:
            raise ValueError("Interview session owner mismatch.")
        context = row.source_context if isinstance(row.source_context, dict) else {}
        plan = context.get("assessment_plan")
        if isinstance(plan, dict) and plan.get("question_code") == row.question_code:
            plans[row.question_code] = plan
        preceding = context.get("preceding_turn")
        if isinstance(preceding, dict):
            turn = preceding.get("turn")
            if isinstance(turn, dict):
                completed[turn["sequence"]] = turn
                if preceding.get("status") == "success":
                    batches.extend(preceding.get("observations", []))
    previous = None
    if data.sequence > 1:
        previous_row = next((r for r in rows if r.sequence == data.sequence - 1), None)
        if previous_row is None:
            raise RuntimeError("Previous interview question is not ready.")
        last = getattr(data, "last_interview", None)
        if (previous_row.question_code != data.last_question_code
                or getattr(last, "question", None) != previous_row.question):
            raise ValueError("Last interview does not match its saved question.")
        context = previous_row.source_context if isinstance(previous_row.source_context, dict) else {}
        previous = {"turn_id": previous_row.sequence, "sequence": previous_row.sequence,
            "question_code": previous_row.question_code, "question": previous_row.question,
            "answer": getattr(last, "answer", None) or "", "assessment_plan": context.get("assessment_plan")}
        completed[previous_row.sequence] = previous
    elif data.last_question_code is not None:
        raise ValueError("First interview question cannot have a previous code.")
    turns = [completed[k] for k in sorted(completed)]
    technical = [t for t in turns if t["question_code"].startswith("S_")]
    valid = []
    for item in batches:
        try:
            batch = validate_observations({"observations": [item]}, technical, [item["turn_id"]])
            candidate = valid + batch.observations
            build_ledger(candidate, technical)
            valid = candidate
        except (ValueError, TypeError, KeyError):
            # Live state is a hint. Final evaluation reprocesses authoritative input.
            continue
    target = previous["turn_id"] if previous and previous["question_code"].startswith("S_") else None
    payload = dump({"target_turn_id": target, "turns": technical,
        "prior_observations": [o.model_dump() for o in valid]}) if target else ""
    history = "\n".join(f"Q: {t['question']}\nA: {t['answer']}" for t in turns)
    schema = dump(ObservationBatch.model_json_schema()) if target else ""
    ensure_context_budget(payload, history, schema)
    return {"turns": technical, "previous": previous, "prior": valid, "plans": plans,
        "evidence_context": payload, "history": history, "evidence_schema": schema}


def generated_context(source, plan, live, observations, data):
    context = dict(source or {})
    context["request_sha256"] = request_sha256(data)
    if isinstance(plan, dict):
        context["assessment_plan"] = plan
    previous = live["previous"]
    if previous:
        preceding = {"turn": previous, "status": "deferred", "observations": []}
        if previous["question_code"].startswith("S_") and isinstance(observations, list):
            try:
                batch = validate_observations({"observations": observations}, live["turns"], [previous["turn_id"]])
                build_ledger(live["prior"] + batch.observations, live["turns"])
                preceding.update(status="success", observations=[o.model_dump() for o in batch.observations])
            except (ValueError, TypeError, KeyError) as exc:
                preceding.update(status="error", error_type=type(exc).__name__)
        elif observations is not None and previous["question_code"].startswith("S_"):
            preceding.update(status="error", error_type="InvalidLiveObservation")
        context["preceding_turn"] = preceding
    return context
