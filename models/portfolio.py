"""Internal pipeline values; API/event and SQLAlchemy contracts remain separate."""
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

Purpose=Literal["rationale","knowing_use","depth","tradeoff"]
UsageScope=Literal["self_used","team_used","listed_only","learning","negated","unclear"]


class PortfolioTitleDraft(BaseModel):
    """Capture candidates; validate each independently before choosing a title."""
    model_config=ConfigDict(extra="ignore")
    project_name: Any=None
    project_name_source_id: Any=None
    project_description: Any=None
    project_description_source_ids: Any=Field(default_factory=list)


class DirectStarterDraft(PortfolioTitleDraft):
    """One response contains a title and a question; no separate title call."""
    model_config=ConfigDict(extra="forbid")
    question: str=Field(min_length=1,max_length=140)
    purpose: Purpose
    question_intent: Literal["experience_detail","role_clarification","applicability_check"]
    usage_scope: UsageScope
    evidence_ids: list[str]=Field(min_length=1,max_length=6)


class PortfolioQuestionChoice(BaseModel):
    """The planner selects an existing question; it never rewrites one."""
    model_config = ConfigDict(extra="forbid", strict=True)
    starter_question_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(min_length=1, max_length=9)
