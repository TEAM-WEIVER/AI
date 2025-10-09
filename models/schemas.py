from pydantic import BaseModel
from typing import List, Optional

from models.extract import ExtractionResult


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

class skillFitResult(BaseModel):
    company_id: int
    company_name: str
    jd_id: int
    title: str
    similarity: float