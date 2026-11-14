"""Verbatim grounding and deterministic evidence transitions (no model calls)."""
import json
from collections import Counter

from models.assessment import EvidenceRecord, ObservationBatch, SessionAssessment
from modules.assessment_policy import ASSESSMENT_CRITERIA


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def validate_observations(batch, turns, target_ids):
    batch = ObservationBatch.model_validate(batch)
    ids = [o.turn_id for o in batch.observations]
    if Counter(ids) != Counter(target_ids) or len(ids) != len(set(ids)):
        raise ValueError("Observation turn coverage mismatch.")
    lookup = {t["turn_id"]: t for t in turns}
    for observation in batch.observations:
        answer = lookup[observation.turn_id]["answer"]
        for check in observation.checks:
            if not answer.strip() and check.signal != "insufficient_input":
                raise ValueError("Missing answer must remain insufficient input.")
            quotes = [e.quote for e in check.evidence]
            if len(quotes) != len(set(quotes)):
                raise ValueError("Duplicate evidence in one observation.")
            for evidence in check.evidence:
                if not evidence.quote.strip() or answer.count(evidence.quote) != 1:
                    raise ValueError("Evidence must identify one verbatim answer span.")
                for ref in evidence.related:
                    if (ref.turn_id >= observation.turn_id or ref.turn_id not in lookup
                            or not ref.quote.strip()
                            or lookup[ref.turn_id]["answer"].count(ref.quote) != 1):
                        raise ValueError("Evidence relation is outside comparable prior input.")
                    if (evidence.relation in ("duplicate", "supersedes", "retracts")
                            and ref.criterion != check.criterion):
                        raise ValueError("A destructive relation cannot modify another criterion.")
                    current_project = (lookup[observation.turn_id].get("source") or {}).get("group_id")
                    prior_project = (lookup[ref.turn_id].get("source") or {}).get("group_id")
                    if current_project and prior_project and current_project != prior_project:
                        raise ValueError("Evidence relation crosses unrelated project sources.")
    return batch


def build_ledger(observations, turns):
    lookup = {t["turn_id"]: t for t in turns}
    ledger, by_quote = [], {}
    for observation in sorted(observations, key=lambda o: o.turn_id):
        turn = lookup[observation.turn_id]
        for check in observation.checks:
            for evidence in check.evidence:
                start = turn["answer"].index(evidence.quote)
                key = (observation.turn_id, check.criterion, evidence.quote)
                related = []
                for ref in evidence.related:
                    # A prior technical claim may later be compared for consistency.
                    # Reuse its raw span in the current criterion without altering the source criterion.
                    target = by_quote.get((ref.turn_id, check.criterion, ref.quote))
                    if target is None:
                        prior = lookup[ref.turn_id]
                        position = prior["answer"].index(ref.quote)
                        ref_key = (ref.turn_id, check.criterion, ref.quote)
                        target = EvidenceRecord(id=f"ev_{len(ledger) + 1:04d}",
                            turn_id=ref.turn_id, sequence=prior["sequence"], question_code=prior["question_code"],
                            criterion=check.criterion, origin="comparison_anchor", quote=ref.quote,
                            observation="이후 관찰의 비교 대상으로 연결된 이전 답변의 원문 주장",
                            episode=evidence.episode, actor="unclear", scope="이전 원문의 비교 참조; 독립 역량 관찰 아님",
                            polarity="neutral", start=position, end=position + len(ref.quote))
                        ledger.append(target)
                        by_quote[ref_key] = target
                    related.append(target)
                record = EvidenceRecord(**evidence.model_dump(), id=f"ev_{len(ledger) + 1:04d}",
                    turn_id=observation.turn_id, sequence=turn["sequence"], question_code=turn["question_code"],
                    criterion=check.criterion, start=start, end=start + len(evidence.quote),
                    related_evidence_ids=[r.id for r in related])
                if evidence.relation == "duplicate":
                    record.status = "duplicate"
                elif evidence.relation in ("supersedes", "retracts"):
                    for target in related:
                        target.status = "superseded" if evidence.relation == "supersedes" else "retracted"
                if evidence.relation == "add" and any(r.criterion == record.criterion
                        and r.quote == record.quote and r.scope == record.scope and r.episode == record.episode
                        and r.status == "active" and r.origin == "turn_observation" for r in ledger):
                    record.status = "duplicate"
                ledger.append(record)
                by_quote[key] = record
    return ledger


def validate_assessment(result, ledger, observations):
    result = SessionAssessment.model_validate(result).model_copy(deep=True)
    evidence = {e.id: e for e in ledger}
    for assessment in result.assessments:
        checks = [c for o in observations for c in o.checks if c.criterion == assessment.criterion]
        observed = any(c.signal in ("concrete", "weak_response") for c in checks)
        all_missing = bool(checks) and all(c.signal == "insufficient_input" for c in checks)
        if all_missing and assessment.assessment_status != "insufficient_input":
            raise ValueError("Missing input cannot be relabeled as unobserved performance.")
        if assessment.assessment_status == "insufficient_input" and not all_missing:
            raise ValueError("Existing answer input cannot be hidden as missing input.")
        if assessment.assessment_status == "not_observed" and (observed or any(c.opportunity == "direct" for c in checks)):
            raise ValueError("Direct or observed performance cannot be hidden as unobserved.")
        primary, context = [], list(assessment.context_evidence_ids)
        for evidence_id in assessment.evidence_ids:
            row = evidence.get(evidence_id)
            if row is None or row.status != "active":
                raise ValueError("Assessment uses missing or inactive evidence.")
            if row.criterion == assessment.criterion:
                primary.append(evidence_id)
            elif evidence_id not in context:
                # Cross-criterion context may explain a judgment, but cannot establish its score.
                context.append(evidence_id)
        if any(key not in evidence for key in context):
            raise ValueError("Assessment context uses missing evidence.")
        assessment.evidence_ids = primary
        assessment.context_evidence_ids = [key for key in context if key not in primary]
        if assessment.assessment_status == "scored":
            if not observed:
                raise ValueError("A score requires observed performance.")
            if not primary:
                raise ValueError("A score requires primary evidence for its own criterion.")
            if not any(evidence[e].origin == "turn_observation" for e in assessment.evidence_ids):
                raise ValueError("Reference-only claims cannot create a competency score.")
            if assessment.criterion == "consistency" and len(assessment.evidence_ids) < 2:
                raise ValueError("Consistency requires comparable verbatim claims.")
            if assessment.criterion in ("collaboration", "learning") and assessment.score >= 3:
                if not any(evidence[e].actor == "self" for e in assessment.evidence_ids):
                    raise ValueError("Personal behavioral evidence is required for behavioral proficiency.")
    return result


def measurement_coverage(observations, ledger):
    result = {}
    for criterion in ASSESSMENT_CRITERIA:
        checks = [c for o in observations for c in o.checks if c.criterion == criterion]
        active = [e for e in ledger if e.criterion == criterion and e.status == "active" and e.origin == "turn_observation"]
        result[criterion] = {"reviewed_turns": len(checks),
            "direct_opportunities": sum(c.opportunity == "direct" for c in checks),
            "spontaneous_observations": sum(c.opportunity == "spontaneous" for c in checks),
            "weak_responses": sum(c.signal == "weak_response" for c in checks),
            "active_evidence": len(active), "distinct_episodes": len({e.episode for e in active}),
            "missing_inputs": sum(c.signal == "insufficient_input" for c in checks)}
    return result
