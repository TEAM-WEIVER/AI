"""Evaluation completeness and checkpoint identity, without provider dependencies."""
import hashlib
import json
import math

from models.evaluation import CRITERIA


# Bump this when the model, rubric, comparison context or scoring policy changes.
EVALUATION_VERSION = "2026-11-11.2-evidence-boundaries-luna"


class EvaluationIncompleteError(RuntimeError):
    def __init__(self):
        super().__init__("Interview evaluation is incomplete; retry pending criteria.")


def evaluation_fingerprint(interview, portfolio_context="", question_contexts=None, profile_context=""):
    payload = {"version": EVALUATION_VERSION, "interview": interview.model_dump(),
        "portfolio_context": portfolio_context, "question_contexts": question_contexts,
        "profile_context": profile_context}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def is_complete_evaluation(report, expected_turns):
    """Accept complete legacy reports, but never cached empty/partial results."""
    value = report.model_dump() if hasattr(report, "model_dump") else report
    if not isinstance(value, dict) or not expected_turns or value.get("status", "complete") != "complete":
        return False
    if value.get("method") == "evidence_then_session":
        return _complete_evidence_report(value, expected_turns)
    summaries = value.get("criteria_summary", {})
    if not isinstance(summaries, dict) or set(summaries) != set(CRITERIA):
        return False
    averages = []
    for summary in summaries.values():
        if not isinstance(summary, dict):
            return False
        scores = summary.get("scores_per_turn", [])
        if not isinstance(scores, list) or len(scores) != expected_turns or any(type(s) not in (int, float) or not math.isfinite(s) or not 1 <= s <= 5 for s in scores):
            return False
        if any(not isinstance(summary.get(key), list) or len(summary[key]) != expected_turns
                for key in ("rationales", "reasonings", "evidence_quotes")):
            return False
        if any(not isinstance(r, str) or not r.strip() for r in summary["rationales"]):
            return False
        average = summary.get("average_score")
        if type(average) not in (int, float) or not math.isclose(average, sum(scores)/len(scores), abs_tol=1e-9):
            return False
        averages.append(average)
    overall = value.get("overall_score")
    return type(overall) in (int, float) and math.isclose(overall, sum(averages)/len(averages), abs_tol=1e-9)


def _complete_evidence_report(value, expected_turns):
    from models.assessment import EvidenceReport
    from modules.assessment_policy import ASSESSMENT_CRITERIA
    from modules.evidence import measurement_coverage, validate_assessment
    try:
        report = EvidenceReport.model_validate(value)
        if (report.turn_count != expected_turns or not report.blocks
                or set(report.criteria_summary) != set(ASSESSMENT_CRITERIA)):
            return False
        if any(key != row.criterion for key, row in report.criteria_summary.items()):
            return False
        observations, ids = [], []
        for block in report.blocks:
            if block.status != "success" or sorted(block.turn_ids) != sorted(o.turn_id for o in block.observations):
                return False
            ids.extend(block.turn_ids)
            observations.extend(block.observations)
        if sorted(ids) != list(range(1, expected_turns + 1)):
            return False
        if len({b.block_id for b in report.blocks}) != len(report.blocks):
            return False
        if len({e.id for e in report.evidence}) != len(report.evidence):
            return False
        recorded = {(e.turn_id, e.criterion, e.quote): e for e in report.evidence}
        drafts = {(o.turn_id, c.criterion, e.quote): e
            for o in observations for c in o.checks for e in c.evidence}
        references = {(ref.turn_id, key[1], ref.quote)
            for key, draft in drafts.items() for ref in draft.related}
        if (set(recorded) != set(drafts) | references
                or any(row.origin != "comparison_anchor" for key, row in recorded.items() if key not in drafts)):
            return False
        for key, draft in drafts.items():
            row = recorded[key]
            if row.origin != "turn_observation":
                return False
            if any(getattr(row, field) != getattr(draft, field) for field in type(draft).model_fields):
                return False
            expected_related = []
            for ref in draft.related:
                if draft.relation in ("duplicate", "supersedes", "retracts") and ref.criterion != key[1]:
                    return False
                target = recorded.get((ref.turn_id, key[1], ref.quote))
                if target is None or ref.turn_id >= row.turn_id:
                    return False
                expected_related.append(target.id)
            if row.related_evidence_ids != expected_related:
                return False
        if any(e.turn_id not in ids or e.start < 0 or e.end - e.start != len(e.quote) for e in report.evidence):
            return False
        if [row.id for row in report.evidence] != [f"ev_{i:04d}" for i in range(1, len(report.evidence) + 1)]:
            return False
        validated = validate_assessment({"assessments": list(report.criteria_summary.values())}, report.evidence, observations)
        if {a.criterion: a for a in validated.assessments} != report.criteria_summary:
            return False
        if report.measurement_coverage != measurement_coverage(observations, report.evidence):
            return False
        expected = len(report.blocks) + 1
        return (report.coverage == {"expected": expected, "succeeded": expected, "failed": 0}
            and report.assessment_error_type is None)
    except (ValueError, TypeError, KeyError):
        return False


def require_complete_evaluation(report, expected_turns):
    if not is_complete_evaluation(report, expected_turns):
        raise EvaluationIncompleteError()
