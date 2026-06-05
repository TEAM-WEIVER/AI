from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar, Optional, Any
from pydantic import BaseModel, Field, AwareDatetime, UUID4, TypeAdapter, Annotated, Union

# 페이로드 제네릭 타입
DataT = TypeVar('DataT')

class EventType(str, Enum):
    # Spring -> AI
    APPLICANT_PROFILE_CHANGED = "APPLICANT_PROFILE_CHANGED"
    JD_ANALYSIS_REQUESTED = "JD_ANALYSIS_REQUESTED"
    APPLICANT_ANALYSIS_REQUESTED = "APPLICANT_ANALYSIS_REQUESTED"
    MATCHING_REQUESTED = "MATCHING_REQUESTED"
    INTERVIEW_QUESTION_REQUESTED = "INTERVIEW_QUESTION_REQUESTED"
    INTERVIEW_TRANSCRIPT_SAVE_REQUESTED = "INTERVIEW_TRANSCRIPT_SAVE_REQUESTED"
    INTERVIEW_REPORT_REQUESTED = "INTERVIEW_REPORT_REQUESTED"
    
    # AI -> Spring
    APPLICANT_PROFILE_SYNC_COMPLETED = "APPLICANT_PROFILE_SYNC_COMPLETED"
    JD_ANALYSIS_COMPLETED = "JD_ANALYSIS_COMPLETED"
    APPLICANT_ANALYSIS_COMPLETED = "APPLICANT_ANALYSIS_COMPLETED"
    MATCHING_COMPLETED = "MATCHING_COMPLETED"
    INTERVIEW_QUESTION_GENERATED = "INTERVIEW_QUESTION_GENERATED"
    INTERVIEW_TRANSCRIPT_SAVED = "INTERVIEW_TRANSCRIPT_SAVED"
    INTERVIEW_REPORT_COMPLETED = "INTERVIEW_REPORT_COMPLETED"

class EventEnvelope(BaseModel, Generic[DataT]):
    event_id: str = Field(..., description="메시지 고유 ID (UUIDv4 또는 ULID)")
    event_type: EventType = Field(..., description="이벤트 종류")
    correlation_id: Optional[str] = Field(default=None, description="응답 시 원본 요청의 event_id")
    occurred_at: AwareDatetime = Field(..., description="이벤트 발생 시각 (ISO-8601, 오프셋 포함)")
    version: str = Field(default="1.0", description="스키마 버전")
    data: DataT

# region 구직자 프로필 동기화
class Education(BaseModel):
    education_level: str
    school_name: str
    major: Optional[str] = None
    graduation_status: str

class Experience(BaseModel):
    experience_name: str
    position_title: str
    employment_type: str
    start_date: str
    end_date: str
    responsibilities: str

class EssayItem(BaseModel):
    id: int
    question: str
    answer: str

# Request Data (Spring -> AI)
class ApplicantProfileChangedData(BaseModel):
    applicant_id: int
    applicant_name: str
    educations: list[Education]
    experiences: list[Experience]
    certifications: list[str]
    essay: list[EssayItem]

# Response Data (AI -> Spring)
class ApplicantProfileSyncCompletedData(BaseModel):
    applicant_id: int
    synced: bool

# endregion

# region 면접 질문 요청 및 생성

class LastInterview(BaseModel):
    question: Optional[str] = None
    answer: Optional[str] = None

# Request Data (Spring -> AI)
class InterviewQuestionRequestedData(BaseModel):
    applicant_id: int
    applicant_name: str
    interview_session_id: UUID4 # string UUID 형식 강제 검증
    last_question_code: Optional[str] = None
    sequence: int
    job: str
    role: str
    last_interview: LastInterview

# Response Data (AI -> Spring)
class InterviewQuestionGeneratedData(BaseModel):
    applicant_id: int
    interview_session_id: UUID4
    next_question_code: str
    sequence: int
    question: str

# endregion

# region JD 분석
class WorkStyle(BaseModel):
    progress_speed: str
    decision_maker: str
    role_definition: str
    operating_system: str

# Request Data (Spring -> AI)
class JdAnalysisRequestedData(BaseModel):
    jd_id: int
    company_id: int
    title: str
    job_category: str
    detailed_job: str
    job_description: str
    requirements: str
    qualifications: str
    preferred_qualifications: str
    required_skills: list[str]
    company_culture: str
    work_style: WorkStyle

# Response Data (AI -> Spring)
class JdAnalysisCompletedData(BaseModel):
    jd_id: int
    company_id: int
    original_text: str
    embedding: list[float]
# endregion

RequestEventUnion = Annotated[
    Union[
        ApplicantProfileChangedData,
        InterviewQuestionRequestedData,
        JdAnalysisRequestedData,
        ApplicantProfileSyncCompletedData,
        InterviewQuestionGeneratedData,
        JdAnalysisCompletedData
    ],
    Field(discriminator='event_type') # event_type 필드를 기준으로 모델을 자동 선택
]

# TypeAdapter를 사용해 JSON 파싱을 한 번에 처리하는 파서 객체 생성
EventParser = TypeAdapter(RequestEventUnion)