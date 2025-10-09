from pydantic import BaseModel
from typing import Optional, Dict

class EvalRequest(BaseModel):
    question: str
    answer: str
    
class CategoryResult(BaseModel):
    score: int
    rationale: str

class EvalResponse(BaseModel):
    scores: Dict[str, CategoryResult]
    overall_comment: str