from pydantic import BaseModel
from typing import List, Optional, Dict


class UserSkillKeywordRequest(BaseModel):
    user_id: int
    question: str
    answer: str

class HybridMatchRequest(BaseModel):
    company_id: int
    jd_skills: List[str]
    company_name: str
    jd_id: int
    title: str
    job_details: str
    job_description: str
    jd_preferred: str
    requirements: str

class UserSkillfitEmbeddingCreate(BaseModel):
    user_id: int
    resume_exp: str
    essays: str
    interview: str