from pydantic import BaseModel, RootModel, Field
from typing import List, Optional, Dict

from models.extract import ExtractionCultureResult

# 구직자용 API 스키마 정의
# region
class UserProfile(BaseModel):
    user_id: int
    education: Optional[str] = None
    experiences: Optional[str] = None
    certifications: Optional[str] = None

class ResumeRequest(BaseModel):
    user_profile: UserProfile
    user_name: str

class ResumeResponse(BaseModel):
    user_id: int
    user_name: str

class Turn(BaseModel):
    question: str
    answer: str

class InterviewData(BaseModel):
    turns: List[Turn]

class ExtractRequest(BaseModel):
    user_id: int
    user_name: str
    culture_interview: InterviewData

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
    state: Optional[int] = None
    last_question_code: Optional[str] = None
    job: str
    essays: Optional[str] = None
    role: str
    interview_history: Optional[List[InterviewHistoryEntry]] = []

class InterviewResponse(BaseModel):
    session_id: int
    result: str
    state: Optional[int] = None
    question_code: Optional[str] = None
    next_question_code: Optional[str] = None

class InsertInterviewResultRequest(BaseModel):
    user_profile: UserProfile
    user_name: str
    essays: List[Essay]                     # 자소서
    skill_interview: InterviewData          # 기술 면접 내용
    culture_interview: InterviewData        # 인성 면접 내용

class InsertInterviewResultResponse(BaseModel):
    user_id: int
    extracted_culturefit: ExtractionCultureResult
    culture_axis: Dict[str, float]

class EvaluationRequest(BaseModel):
    user_id: int
    user_name: str
    skill_interview: InterviewData

class EvaluationCriteriaDetail(BaseModel):
    average_score: float = Field(..., description="해당 기준의 평균 점수")
    scores_per_turn: List[float] = Field(..., description="턴별 점수 리스트")
    rationales: List[str] = Field(..., description="점수 부여에 대한 핵심 근거")
    reasonings: List[str] = Field(..., description="상세 추론 과정 (Chain of Thought)")
    evidence_quotes: List[Optional[str]] = Field(..., description="답변에서 인용한 증거 문장 (없을 경우 null 포함 가능)")

class EvaluationResult(BaseModel):
    criteria_summary: Dict[str, EvaluationCriteriaDetail] = Field(
        ..., 
        description="평가 기준별 상세 결과 (Key: consistency, logic, adaptability 등)"
    )
    overall_score: float = Field(..., description="전체 종합 평균 점수")

class EvaluationResponse(BaseModel):
    user_id: int = Field(..., description="사용자 ID")
    user_name: str = Field(..., description="사용자 이름")
    skill_tags: List[str] = Field(..., description="추출된 스킬 태그 리스트")
    user_provided_tags: List[str] = Field(..., description="사용자가 직접 입력한 태그 리스트")
    evaluation: EvaluationResult = Field(..., description="상세 평가 결과 객체")

# endregion

# 기업용 API 스키마 정의
# region
class HybridMatchRequest(BaseModel):
    company_id: int
    jd_skills: List[str]
    jd_id: int
    requirements: str

class HybridMatchResult(BaseModel):
    user_id: int
    skill_score: float
    culture_score: float
    final_score: float
    reason: str

class HybridMatchResponse(RootModel):
    root: List[HybridMatchResult]

class ExtractCultureRequest(BaseModel):
    company_id: int
    company_name: str
    question: str
    answer: str

class ExtractCultureResponse(BaseModel):
    company_id: int
    original_text: str
    embedding: List[float]

class JDEmbeddingCreate(BaseModel):
    company_id: int = Field(
        ..., description="회사의 고유 ID"
    )
    company_name: str = Field(
        ..., description="회사의 이름"
    )    
    jd_id: int = Field(
        ..., description="채용 공고의 고유 ID"
    )
    requirements: str = Field(
        ..., description="[Hard Filter] 절대적인 필수 자격 요건 텍스트. 지원자를 최종적으로 걸러내는 HardFilter 모듈의 입력으로 사용."
    )
    title: str = Field(
        ..., description="채용 제목"
    )
    job_details: str = Field(
        ..., description="세부 직무/담당 업무 텍스트."
    )
    jd_preferred: str = Field(
        ..., description="우대 사항 텍스트"
    )
    job_description: str = Field(
        ..., description="[채용 정보] 전체 텍스트."
    )
# endregion
