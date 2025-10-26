from pydantic import BaseModel
from typing import List, Optional

from models.extract import ExtractionResult
from models.evaluation import CriteriaOptions


class UserEmbeddingCreate(BaseModel):
    user_id: int
    user_name: str
    original_data: ExtractionResult

class CompanyEmbeddingCreate(BaseModel):
    company_id: int
    company_name: str
    jd_id: int
    title: str
    job_description: str
    requirements: str
    preferential_treatment: str

class SkillFitResult(BaseModel):
    company_id: int
    company_name: str
    jd_id: int
    title: str
    similarity: float

class CultureFitResult(BaseModel):
    company_id: int
    company_name: str
    similarity: float

class ExtractRequest(BaseModel):
    user_id: int
    user_name: str
    question: str
    answer: str

class MatchRequest(BaseModel):
    user_id: int
    education: str
    experiences: str
    certifications: str

class TestTechEvalRequest(BaseModel):
    user_id: int
    user_name: str
    technical_skills: List[str]
    role: str
    question: str
    answer: str

class InterviewRequest(BaseModel):
    user_id: int
    user_name: str
    session_id: int
    state: int
    job: str
    essays: Optional[str] = None
    role: str
    interview_history: Optional[List[str]] = []

class InterviewResponse(BaseModel):
    result: str
    state: int
    evaluation_task: List[CriteriaOptions]