"""Validated pipeline results; HTTP and event schemas are separate transport models."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from modules.assessment_policy import ASSESSMENT_CRITERIA

Criterion = Literal["consistency", "logic", "adaptability", "problem_solving", "collaboration", "learning", "technical_accuracy"]
AssessmentStatus = Literal["scored", "not_observed", "insufficient_evidence", "insufficient_input", "reference_required"]


class StrictResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def reject_blank_text(cls, value):
        if isinstance(value, str) and not value.strip():
            raise ValueError("Structured assessment text must not be blank.")
        return value


class EvidenceReference(StrictResult):
    turn_id: int = Field(ge=1, strict=True)
    criterion: Criterion
    quote: str = Field(min_length=1)


class EvidenceDraft(StrictResult):
    quote: str = Field(min_length=1)
    observation: str = Field(min_length=1)
    episode: str = Field(min_length=1, max_length=160)
    actor: Literal["self", "team", "unclear", "not_applicable"]
    scope: str = Field(min_length=1, max_length=500)
    polarity: Literal["supports", "challenges", "neutral"]
    relation: Literal["add", "compares", "duplicate", "clarifies", "supersedes", "retracts"] = "add"
    related: list[EvidenceReference] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def require_relation_target(self):
        if self.relation != "add" and not self.related:
            raise ValueError("Evidence relation targets do not match operation.")
        return self


class CriterionObservation(StrictResult):
    criterion: Criterion
    opportunity: Literal["direct", "spontaneous", "not_asked"]
    signal: Literal["concrete", "weak_response", "no_evidence", "insufficient_input"]
    rationale: str = Field(min_length=1)
    evidence: list[EvidenceDraft] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def validate_gate(self):
        if self.signal in ("concrete", "weak_response") and not self.evidence:
            raise ValueError("Observed performance requires verbatim evidence.")
        if self.signal in ("no_evidence", "insufficient_input") and self.evidence:
            raise ValueError("Unobserved input cannot contain evidence.")
        if self.signal == "weak_response" and self.opportunity != "direct":
            raise ValueError("Weak performance needs a direct opportunity.")
        if self.signal == "concrete" and self.opportunity == "not_asked":
            raise ValueError("Concrete unsolicited evidence must be spontaneous.")
        if self.opportunity == "spontaneous" and self.signal != "concrete":
            raise ValueError("Spontaneous opportunity requires concrete evidence.")
        if self.signal == "no_evidence" and self.opportunity == "direct":
            raise ValueError("Direct unanswered opportunities must remain visible as weak responses.")
        return self


class TurnObservation(StrictResult):
    turn_id: int = Field(ge=1, strict=True)
    checks: list[CriterionObservation] = Field(min_length=7, max_length=7)

    @model_validator(mode="after")
    def all_criteria(self):
        if {c.criterion for c in self.checks} != set(ASSESSMENT_CRITERIA):
            raise ValueError("Exactly one observation per criterion is required.")
        return self


class ObservationBatch(StrictResult):
    observations: list[TurnObservation]


class EvidenceRecord(EvidenceDraft):
    id: str
    turn_id: int
    sequence: int
    question_code: str | None
    criterion: Criterion
    origin: Literal["turn_observation", "comparison_anchor"] = "turn_observation"
    start: int
    end: int
    status: Literal["active", "duplicate", "superseded", "retracted"] = "active"
    related_evidence_ids: list[str] = Field(default_factory=list)


class CriterionAssessment(StrictResult):
    criterion: Criterion
    assessment_status: AssessmentStatus
    score: int | None = Field(default=None, ge=1, le=5, strict=True)
    rationale: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    context_evidence_ids: list[str] = Field(default_factory=list)
    measurement_scope: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)

    @field_validator("rationale", "measurement_scope")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Assessment explanation must not be blank.")
        return value

    @model_validator(mode="after")
    def score_only_observed(self):
        if (self.assessment_status == "scored") != (self.score is not None):
            raise ValueError("Only scored assessments have a numeric score.")
        if self.assessment_status == "scored" and not self.evidence_ids:
            raise ValueError("A score requires evidence references.")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("Duplicate evidence reference.")
        if len(self.context_evidence_ids) != len(set(self.context_evidence_ids)):
            raise ValueError("Duplicate context evidence reference.")
        return self


class SessionAssessment(StrictResult):
    assessments: list[CriterionAssessment] = Field(min_length=7, max_length=7)

    @model_validator(mode="after")
    def all_criteria(self):
        if {a.criterion for a in self.assessments} != set(ASSESSMENT_CRITERIA):
            raise ValueError("Exactly one assessment per criterion is required.")
        return self


class BlockObservationResult(StrictResult):
    block_id: str
    turn_ids: list[int]
    status: Literal["success", "error"]
    observations: list[TurnObservation] = Field(default_factory=list)
    error_type: str | None = None


class EvidenceReport(StrictResult):
    method: Literal["evidence_then_session"] = "evidence_then_session"
    evaluation_version: str = Field(min_length=1)
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    turn_count: int = Field(ge=1, strict=True)
    status: Literal["complete", "partial", "failed"]
    overall_score: None = None
    criteria_summary: dict[Criterion, CriterionAssessment] = Field(default_factory=dict)
    blocks: list[BlockObservationResult]
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    measurement_coverage: dict[str, dict[str, int]] = Field(default_factory=dict)
    coverage: dict[str, int]
    assessment_error_type: str | None = None
