"""Record grounded observations, then assess each criterion once per session."""
import asyncio
from collections import OrderedDict

import dspy

from models.assessment import BlockObservationResult, EvidenceReport
from modules.evidence import (build_ledger, dump, measurement_coverage, validate_assessment, validate_observations)
from modules.evaluation_state import EVALUATION_VERSION, evaluation_fingerprint
from modules.llm import use_reasoning_lm
from modules.portfolio_context import ensure_context_budget
from signatures.evaluation import AssessInterviewSession, ObserveInterviewBlock, RUBRIC


def evaluation_turns(interview, portfolio_context="", question_contexts=None):
    sources = question_contexts or []
    aligned = len(sources) == len(interview.turns) and all(
        source.get("question") == turn.question for source, turn in zip(sources, interview.turns))
    turns = []
    for index, turn in enumerate(interview.turns, 1):
        matches = [s for s in sources if s.get("question") == turn.question]
        matched = sources[index - 1] if aligned else matches[0] if len(matches) == 1 else {}
        source = matched.get("source") or {}
        code = matched.get("code")
        plan = matched.get("assessment_plan")
        if not isinstance(plan, dict) or plan.get("question_code") != code:
            plan = None
        turns.append({"turn_id": index, "sequence": matched.get("sequence") or index,
            "question_code": code, "question": turn.question, "answer": turn.answer,
            "assessment_plan": plan, "source": source,
            "context_status": "matched" if matched else "unplanned_or_ambiguous",
            "legacy_reference": portfolio_context if question_contexts is None else ""})
    return turns


def transcript_payload(turns, profile_context=""):
    # Project text is sent once per source, not once per follow-up.
    references, rows = {}, []
    for turn in turns:
        row = {k: v for k, v in turn.items() if k not in ("source", "legacy_reference")}
        source = turn["source"]
        if source:
            key = str(source.get("group_id") or turn["question_code"] or turn["turn_id"])
            references[key] = source
            row["project_reference"] = key
        if turn["legacy_reference"]:
            references["legacy"] = {"project_text": turn["legacy_reference"], "status": "unscoped_reference_only"}
        rows.append(row)
    return dump({"turns": rows, "project_references": references,
        "profile_reference_only": profile_context})


class EvalModule:
    def __init__(self, observe=None, assess=None):
        self.observe = observe
        self.assess = assess

    @staticmethod
    def _predict(signature, **inputs):
        with use_reasoning_lm():
            return dspy.Predict(signature)(**inputs, config={"cache": False}).result

    async def _call(self, callback, signature, **inputs):
        def execute():
            result = callback(**inputs) if callback is not None else self._predict(signature, **inputs)
            return getattr(result, "result", result)
        return await asyncio.wait_for(asyncio.to_thread(execute), timeout=90)

    async def run(self, interview_json, portfolio_context="", question_contexts=None,
                  *, profile_context="", checkpoint=None):
        turns = evaluation_turns(interview_json, portfolio_context, question_contexts)
        if not turns:
            raise ValueError("Interview evaluation requires at least one turn.")
        transcript = transcript_payload(turns, profile_context)
        ensure_context_budget(transcript, dump(RUBRIC))
        fingerprint = evaluation_fingerprint(interview_json, portfolio_context, question_contexts, profile_context)
        groups = OrderedDict()
        for turn in turns:
            code = turn["question_code"] or ""
            block_id = "_".join(code.split("_")[:2]) if code.startswith("S_") else "unplanned"
            groups.setdefault(block_id, []).append(turn["turn_id"])
        cached = None
        if isinstance(checkpoint, dict) and checkpoint.get("input_sha256") == fingerprint:
            try:
                cached = EvidenceReport.model_validate(checkpoint["report"])
                if cached.input_sha256 != fingerprint or cached.evaluation_version != EVALUATION_VERSION:
                    cached = None
            except (ValueError, KeyError, TypeError):
                pass
        saved = {b.block_id: b for b in cached.blocks} if cached else {}
        blocks, observations, ledger = [], [], []
        for block_id, target_ids in groups.items():
            prior = saved.get(block_id)
            batch = None
            if prior and prior.status == "success" and prior.turn_ids == target_ids:
                try:
                    batch = validate_observations({"observations": prior.observations}, turns, target_ids)
                    build_ledger(observations + batch.observations, turns)
                except (ValueError, TypeError):
                    batch = None
            try:
                if batch is None:
                    prior_text = dump([o.model_dump() for o in observations])
                    ensure_context_budget(transcript, prior_text)
                    result = await self._call(self.observe, ObserveInterviewBlock, transcript=transcript,
                        target_turn_ids=target_ids, prior_observations=prior_text)
                    batch = validate_observations(result, turns, target_ids)
                candidate = observations + batch.observations
                ledger = build_ledger(candidate, turns)
                observations = candidate
                blocks.append(BlockObservationResult(block_id=block_id, turn_ids=target_ids,
                    status="success", observations=batch.observations))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                blocks.append(BlockObservationResult(block_id=block_id, turn_ids=target_ids,
                    status="error", error_type=type(exc).__name__))
        summary, assessment_error = {}, None
        if all(b.status == "success" for b in blocks):
            # A completed checkpoint is revalidated against the authoritative transcript.
            if cached and cached.status == "complete":
                try:
                    result = validate_assessment({"assessments": list(cached.criteria_summary.values())}, ledger, observations)
                    summary = {a.criterion: a for a in result.assessments}
                except (ValueError, TypeError):
                    pass
            if not summary:
                try:
                    evidence_text = dump([e.model_dump() for e in ledger])
                    observation_text = dump([o.model_dump() for o in observations])
                    ensure_context_budget(transcript, evidence_text, observation_text, dump(RUBRIC))
                    result = await self._call(self.assess, AssessInterviewSession,
                        transcript=transcript, evidence_ledger=evidence_text, observations=observation_text,
                        rubric=dump(RUBRIC))
                    result = validate_assessment(result, ledger, observations)
                    summary = {a.criterion: a for a in result.assessments}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    assessment_error = type(exc).__name__
        succeeded = sum(b.status == "success" for b in blocks) + bool(summary)
        expected = len(blocks) + 1
        return EvidenceReport(evaluation_version=EVALUATION_VERSION, input_sha256=fingerprint,
            turn_count=len(turns), status="complete" if succeeded == expected else "partial" if succeeded else "failed",
            criteria_summary=summary, blocks=blocks, evidence=ledger,
            measurement_coverage=measurement_coverage(observations, ledger),
            coverage={"expected": expected, "succeeded": succeeded, "failed": expected - succeeded},
            assessment_error_type=assessment_error)
