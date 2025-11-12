from pydantic import BaseModel
from typing import List, Optional, Dict


class UserSkillKeywordRequest(BaseModel):
    user_id: int
    question: str
    answer: str

class HybridMatchRequest(BaseModel):
    jd_skills: List[str]