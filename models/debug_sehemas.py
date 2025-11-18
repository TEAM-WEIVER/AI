from pydantic import BaseModel
from typing import List, Optional, Dict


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
