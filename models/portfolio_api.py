"""HTTP contracts for internal question-pool selection."""
from typing import Any
from pydantic import BaseModel, Field, UUID4, model_validator


class StarterQuestionView(BaseModel):
    id: str
    group_id: str
    source_pages: list[int]
    selection_reason: dict[str,Any]
    project_id: str
    project_title: str
    candidate_title: str | None
    title_verified: bool
    kind: str
    purpose: str
    question: str
    target_technology: str | None
    evidence: list[dict[str,Any]]
    generation_mode: str
    warning_pages: list[int]


class QuestionPoolResponse(BaseModel):
    bank_id: str | None
    questions: list[StarterQuestionView]


class SelectPortfolioQuestionsRequest(BaseModel):
    applicant_id: int=Field(gt=0)
    interview_session_id: UUID4
    count: int | None=Field(default=None,ge=1,le=30,strict=True)
    starter_question_ids: list[UUID4] | None=Field(default=None,min_length=1,max_length=30)

    @model_validator(mode="after")
    def validate_selection(self):
        if self.starter_question_ids is not None:
            if len(self.starter_question_ids)!=len(set(self.starter_question_ids)):raise ValueError("Duplicate starter question IDs.")
            if self.count is not None and self.count!=len(self.starter_question_ids):raise ValueError("Count must match selected starter IDs.")
        return self


class SelectedPortfolioQuestionsResponse(BaseModel):
    interview_session_id: str
    bank_id: str | None
    count: int
    starter_question_ids: list[str]
    technical_question_count: int = 3
    portfolio_question_number: int | None = None
