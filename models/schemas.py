from pydantic import BaseModel
from typing import List, Optional, Dict

from models.extract import ExtractionResult, ExtractionCultureResult
from models.evaluation import EvaluationTask


class ResumeRequest(BaseModel):
    user_id: int
    user_name: str
    resume: str

class ResumeResponse(BaseModel):
    user_id: int
    user_name: str
    result: ExtractionResult

class CultureFitResponse(BaseModel):
    user_id: int
    user_name: str
    extracted_culturefit: ExtractionCultureResult

class MatchResponse(BaseModel):
    company_id: int
    company_name: str
    jd_id: int
    title: str
    similarity: float
    reason: str

class MatchErrorResponse(BaseModel):
    detail: str

class FinalAnalysisResponse(BaseModel):
    final_score: Dict[str,float]
    match_response: List[MatchResponse]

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
    education: Optional[str] = None
    experiences: Optional[str] = None
    certifications: Optional[str] = None

class TestTechEvalRequest(BaseModel):
    user_id: int
    user_name: str
    technical_skills: List[str]
    role: str
    question: str
    answer: str

class InterviewHistoryEntry(BaseModel):
    question: str
    answer: str

class InterviewRequest(BaseModel):
    user_id: int
    user_name: str
    session_id: Optional[int] = None
    state: int
    job: str
    essays: Optional[str] = None
    role: str
    interview_history: Optional[List[InterviewHistoryEntry]] = []

class InterviewResponse(BaseModel):
    session_id: int
    result: str
    state: int

class Essay(BaseModel):
    question: str
    answer: str

class ExtractEssayRequest(BaseModel):
    user_id: int
    essay: list[Essay]

class ExtractEssayResponse(BaseModel):
    user_id: int
    user_provided_tags: list[str]
    skill_tags: list[str]