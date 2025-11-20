from pydantic import BaseModel
from typing import List, Optional, Dict

from models.extract import ExtractionResult, ExtractionCultureResult
from models.evaluation import CriterionSummary
from models.hardfilter import HardFilteringResult

# 구직자용 API 스키마 정의
class ResumeRequest(BaseModel):
    user_id: int
    user_name: str
    resume: str

class ResumeResponse(BaseModel):
    user_id: int
    user_name: str
    result: ExtractionResult

class ExtractRequest(BaseModel):
    user_id: int
    user_name: str
    question: str
    answer: str

class CultureFitResponse(BaseModel):
    user_id: int
    user_name: str
    extracted_culturefit: ExtractionCultureResult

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

class UserProfile(BaseModel):
    user_id: int
    education: Optional[str] = None
    experiences: Optional[str] = None
    certifications: Optional[str] = None

class Turn(BaseModel):
    question: str
    answer: str

class InterviewData(BaseModel):
    turns: List[Turn]

class InsertInterviewResultRequest(BaseModel):
    user_profile: UserProfile
    user_name: str
    essays: List[Essay]                     # 자소서
    skill_interview: InterviewData          # 기술 면접 내용
    culture_interview: InterviewData        # 인성 면접 내용

class InsertInterviewResultResponse(BaseModel):
    user_id: int
    extracted_culturefit: ExtractionCultureResult

class EvaluationRequest(BaseModel):
    user_id: int
    user_name: str
    skill_interview: InterviewData

class EvaluationResponse(BaseModel):
    user_id: int
    user_name: str
    skill_tags: List[str]
    user_provided_tags: List[str]
    evaluation: CriterionSummary

# 기업용 API 스키마 정의
class HybridMatchRequest(BaseModel):
    company_id: int
    jd_skills: List[str]
    jd_id: int
    requirements: str

class HybridMatchResponse(BaseModel):
    __root__: List[HardFilteringResult]