from pydantic import BaseModel
from typing import List, Optional, Dict

from models.extract import ExtractionResult

class UserSkillKeywordRequest(BaseModel):
    user_id: int
    question: str
    answer: str

class HybridMatchRequest(BaseModel):
    company_id: int
    jd_skills: List[str]
    jd_id: int
    requirements: str

class UserSkillfitEmbeddingCreate(BaseModel):
    user_id: int
    user_name: str
    resume_exp: str
    essays: str
    interview: str

class JDEmbeddingCreate(BaseModel):
    company_id: int
    company_name: str
    jd_id: int
    title: str
    job_details: str
    job_description: str
    jd_preferred: str
    requirements: str

class DebugSkillFitResult(BaseModel):
    user_id: int
    user_name: str
    similarity: float

class Turn(BaseModel):
    question: str
    answer: str

class InterviewData(BaseModel):
    turns: List[Turn]

class EvaluationRequest(BaseModel):
    interview_data: InterviewData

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

class UserProfile(BaseModel):
    user_id: int
    education: Optional[str] = None
    experiences: Optional[str] = None
    certifications: Optional[str] = None

class Essay(BaseModel):
    question: str
    answer: str

class InsertInterviewResultRequest(BaseModel):
    user_profile: UserProfile
    user_name: str
    essays: List[Essay]                     # 자소서
