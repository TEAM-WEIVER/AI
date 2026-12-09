from enum import Enum
from uuid import UUID
from typing import Generic, TypeVar, Optional, Annotated, Union, List, Dict, Any, Literal
from pydantic import BaseModel, Field, AwareDatetime, UUID4, TypeAdapter
from models.extract import ExtractionCultureResult

# 페이로드 제네릭 타입
DataT = TypeVar('DataT')

class EventType(str, Enum):
    # Spring -> AI
    APPLICANT_PROFILE_CREATED = "APPLICANT_PROFILE_CREATED"
    APPLICANT_PROFILE_CHANGED = "APPLICANT_PROFILE_CHANGED"
    JD_ANALYSIS_REQUESTED = "JD_ANALYSIS_REQUESTED"
    APPLICANT_ANALYSIS_REQUESTED = "APPLICANT_ANALYSIS_REQUESTED"
    MATCHING_REQUESTED = "MATCHING_REQUESTED"
    INTERVIEW_QUESTION_REQUESTED = "INTERVIEW_QUESTION_REQUESTED"
    INTERVIEW_TRANSCRIPT_SAVE_REQUESTED = "INTERVIEW_TRANSCRIPT_SAVE_REQUESTED"
    INTERVIEW_REPORT_REQUESTED = "INTERVIEW_REPORT_REQUESTED"
    POSTING_JD_ANALYSIS_REQUESTED = "POSTING_JD_ANALYSIS_REQUESTED"
    
    # AI -> Spring
    APPLICANT_PROFILE_SYNC_COMPLETED = "APPLICANT_PROFILE_SYNC_COMPLETED"
    JD_ANALYSIS_COMPLETED = "JD_ANALYSIS_COMPLETED"
    APPLICANT_ANALYSIS_COMPLETED = "APPLICANT_ANALYSIS_COMPLETED"
    MATCHING_COMPLETED = "MATCHING_COMPLETED"
    INTERVIEW_QUESTION_GENERATED = "INTERVIEW_QUESTION_GENERATED"
    INTERVIEW_TRANSCRIPT_SAVED = "INTERVIEW_TRANSCRIPT_SAVED"
    INTERVIEW_REPORT_COMPLETED = "INTERVIEW_REPORT_COMPLETED"
    POSTING_JD_ANALYSIS_COMPLETED = "POSTING_JD_ANALYSIS_COMPLETED"
    POSTING_ANALYSIS_REQUESTED = "POSTING_ANALYSIS_REQUESTED"
    POSTING_ANALYSIS_COMPLETED = "POSTING_ANALYSIS_COMPLETED"

class EventEnvelope(BaseModel, Generic[DataT]):
    event_id: str = Field(..., description="메시지 고유 ID (UUIDv4 또는 ULID)")
    event_type: EventType = Field(..., description="이벤트 종류")
    correlation_id: Optional[str] = Field(default=None, description="응답 시 원본 요청의 event_id")
    occurred_at: AwareDatetime = Field(..., description="이벤트 발생 시각 (ISO-8601, 오프셋 포함)")
    version: str = Field(default="1.0", description="스키마 버전")
    data: DataT

# region 구직자 분석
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
    end_date: Optional[str] = None
    responsibilities: Optional[str] = None

class Award(BaseModel):
    id: int
    award_name: str
    issuer: Optional[str] = None
    award_date: str

class EssayItem(BaseModel):
    id: int
    question: str
    answer: str

# Request Data (Spring -> AI)
class PortfolioFileData(BaseModel):
    bucket: str = Field(min_length=3, max_length=63)
    key: str = Field(min_length=1, max_length=1024)
    file_name: str
    file_size: int = Field(ge=0)
    version_id: Optional[str] = Field(default=None, min_length=1, max_length=1024)


class ProfilePortfolioData(BaseModel):
    portfolio_id: int
    file: Optional[PortfolioFileData] = None


class ApplicantProfileChangedData(BaseModel):
    applicant_id: int
    applicant_name: str
    educations: list[Education]
    experiences: list[Experience]
    certifications: list[str]
    essay: list[EssayItem]
    awards: list[Award] = Field(default_factory=list)
    portfolio: Optional[ProfilePortfolioData] = None

class ApplicantProfileChangedEvent(EventEnvelope[ApplicantProfileChangedData]):
    event_type: Literal[EventType.APPLICANT_PROFILE_CHANGED]

class ApplicantProfileCreatedEvent(EventEnvelope[ApplicantProfileChangedData]):
    event_type: Literal[EventType.APPLICANT_PROFILE_CREATED]

# Response Data (AI -> Spring)
class ApplicantProfileSyncCompletedData(BaseModel):
    applicant_id: int
    synced: bool

class ApplicantProfileSyncCompletedEvent(EventEnvelope[ApplicantProfileSyncCompletedData]):
    event_type: Literal[EventType.APPLICANT_PROFILE_SYNC_COMPLETED]

class ApplicantAnalysisRequestedData(ApplicantProfileChangedData):
    submission_version: int = Field(ge=1, description="지원자별 단조 증가하는 제출 버전. 재전달 시 동일 값 유지")

class ApplicantAnalysisRequestedEvent(EventEnvelope[ApplicantAnalysisRequestedData]):
    event_type: Literal[EventType.APPLICANT_ANALYSIS_REQUESTED]

PortfolioIssue = Literal["encrypted", "too_many_pages", "text_too_long", "no_text", "unreadable"]

class ApplicantAnalysisError(BaseModel):
    stage: Literal["PROFILE_SAVE", "EMBEDDING", "PORTFOLIO_DOWNLOAD", "PORTFOLIO_ANALYSIS", "ANALYSIS"]
    code: Literal["S3_DOWNLOAD_FAILED", "LLM_UNAVAILABLE", "DB_ERROR", "INTERNAL"]

class ApplicantAnalysisCompletedData(BaseModel):
    applicant_id: int
    submission_version: int = Field(ge=1)
    # Results stored before `outcome` existed were all successes.
    outcome: Literal["SUCCEEDED", "FAILED"] = "SUCCEEDED"
    # A FAILED result carries only `error`; the analysis fields are null.
    skill_tags: Optional[List[str]] = None
    job: Optional[str] = None
    role: Optional[str] = None
    portfolio_status: Optional[Literal["pdf", "none", "unavailable"]] = None
    # Only with portfolio_status="unavailable": why the file could not be read.
    portfolio_issue: Optional[PortfolioIssue] = None
    error: Optional[ApplicantAnalysisError] = None

class ApplicantAnalysisCompletedEvent(EventEnvelope[ApplicantAnalysisCompletedData]):
    event_type: Literal[EventType.APPLICANT_ANALYSIS_COMPLETED]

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
    posting_public_id: Optional[UUID4] = None

class InterviewQuestionRequestedEvent(EventEnvelope[InterviewQuestionRequestedData]):
    event_type: Literal[EventType.INTERVIEW_QUESTION_REQUESTED]

# Response Data (AI -> Spring)
class InterviewQuestionGeneratedData(BaseModel):
    applicant_id: int
    interview_session_id: UUID4
    next_question_code: str
    sequence: int
    question: str

class InterviewQuestionGeneratedEvent(EventEnvelope[InterviewQuestionGeneratedData]):
    event_type: Literal[EventType.INTERVIEW_QUESTION_GENERATED]

# endregion

# region 면접 결과 저장 및 평가

class InterviewTurn(BaseModel):
    question: str
    answer: str

class InterviewDataPayload(BaseModel):
    turns: List[InterviewTurn]

class InterviewTranscriptSaveRequestedData(BaseModel):
    applicant_id: int
    interview_session_id: str
    skill_interview: InterviewDataPayload
    culture_interview: InterviewDataPayload

class InterviewTranscriptSaveRequestedEvent(EventEnvelope[InterviewTranscriptSaveRequestedData]):
    event_type: Literal[EventType.INTERVIEW_TRANSCRIPT_SAVE_REQUESTED]

class InterviewTranscriptSavedData(BaseModel):
    applicant_id: int
    interview_session_id: str
    saved: bool

class InterviewTranscriptSavedEvent(EventEnvelope[InterviewTranscriptSavedData]):
    event_type: Literal[EventType.INTERVIEW_TRANSCRIPT_SAVED]

class InterviewReportRequestedData(BaseModel):
    applicant_id: int
    interview_session_id: str
    posting_public_id: Optional[UUID4] = None

class InterviewReportRequestedEvent(EventEnvelope[InterviewReportRequestedData]):
    event_type: Literal[EventType.INTERVIEW_REPORT_REQUESTED]

class InterviewReportCompletedData(BaseModel):
    applicant_id: int
    interview_session_id: str
    applicant_name: str
    skill_tags: List[str]
    user_provided_tags: List[str]
    evaluation: Dict[str, Any]  # 7개 기준의 증거 기반 평가 결과 (단일 형식)
    extracted_culturefit: ExtractionCultureResult
    culture_axis: Dict[str, float]

class InterviewReportCompletedEvent(EventEnvelope[InterviewReportCompletedData]):
    event_type: Literal[EventType.INTERVIEW_REPORT_COMPLETED]

# endregion

# region JD 분석
class WorkStyle(BaseModel):
    progress_speed: str
    decision_maker: str
    role_definition: str
    operating_system: str

# Request Data (Spring -> AI)
class JDAnalysisRequestedData(BaseModel):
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

class JDAnalysisRequestedEvent(EventEnvelope[JDAnalysisRequestedData]):
    event_type: Literal[EventType.JD_ANALYSIS_REQUESTED]

# Response Data (AI -> Spring)
class JDAnalysisCompletedData(BaseModel):
    jd_id: int
    company_id: int
    original_text: str
    embedding: list[float]

class JDAnalysisCompletedEvent(EventEnvelope[JDAnalysisCompletedData]):
    event_type: Literal[EventType.JD_ANALYSIS_COMPLETED]

# endregion

# region 공고 JD 분석 (WEI-16 ①: 구직자가 붙여넣은 공고)

# Request Data (Spring -> AI)
class PostingJdAnalysisRequestedData(BaseModel):
    applicant_id: int
    posting_public_id: UUID
    company_name: str
    position_name: str
    # 채용 사이트에서 붙여넣은 원문. 메뉴·복리후생 같은 잡음이 섞여 있다.
    description: str

class PostingJdAnalysisRequestedEvent(EventEnvelope[PostingJdAnalysisRequestedData]):
    event_type: Literal[EventType.POSTING_JD_ANALYSIS_REQUESTED]

# Response Data (AI -> Spring)
class PostingJdAnalysisError(BaseModel):
    stage: Literal["JD_ANALYSIS"]
    code: Literal["LLM_UNAVAILABLE", "DB_ERROR", "INTERNAL"]

class JdExperienceLevel(BaseModel):
    type: Literal["ENTRY", "EXPERIENCED", "ANY", "UNKNOWN"]
    min_years: Optional[int] = Field(default=None, ge=0)

class JdRequirement(BaseModel):
    # 공고 안에서 고유한 ID(R1, P1…). 공고 분석(②)의 충족 여부가 이 ID를 가리킨다.
    requirement_id: str
    kind: Literal["REQUIRED", "PREFERRED"]
    text: str
    skills: List[str] = Field(default_factory=list)

class JdTechSkill(BaseModel):
    skill: str
    level: Literal["REQUIRED", "PREFERRED", "MENTIONED"]

class JdCultureSignal(BaseModel):
    text: str
    source: Literal["JD", "COMPANY_SITE"]
    source_url: Optional[str] = None

class PostingJdAnalysisCompletedData(BaseModel):
    applicant_id: int
    posting_public_id: UUID
    outcome: Literal["SUCCEEDED", "FAILED"]
    # A FAILED result carries only `error`; the analysis fields are null or empty.
    error: Optional[PostingJdAnalysisError] = None
    # INSUFFICIENT (이미지 공고 등)도 실패가 아니라 SUCCEEDED다.
    jd_status: Optional[Literal["OK", "INSUFFICIENT"]] = None
    job: Optional[str] = None
    role: Optional[str] = None
    experience_level: Optional[JdExperienceLevel] = None
    responsibilities: List[str] = Field(default_factory=list)
    requirements: List[JdRequirement] = Field(default_factory=list)
    tech_stack: List[JdTechSkill] = Field(default_factory=list)
    culture_signals: List[JdCultureSignal] = Field(default_factory=list)

class PostingJdAnalysisCompletedEvent(EventEnvelope[PostingJdAnalysisCompletedData]):
    event_type: Literal[EventType.POSTING_JD_ANALYSIS_COMPLETED]

# endregion

# region 공고 분석 (WEI-16 ②: JD x 공고별 서류 교차)

# Request Data (Spring -> AI)
class PostingContent(BaseModel):
    # ①과 같은 공고 원문. 여분 필드(url 등)는 무시한다.
    company_name: str
    position_name: str
    description: str

class PostingEssayItem(BaseModel):
    # 공고별 자기소개서에는 id가 없다. 순서로 구분한다.
    question: str
    answer: str

class PostingAnalysisRequestedData(BaseModel):
    applicant_id: int
    applicant_name: str
    posting_public_id: UUID
    submission_version: int = Field(ge=1, description="공고별 단조 증가하는 제출 버전. 재전달 시 동일 값 유지")
    posting: PostingContent
    educations: list[Education]
    experiences: list[Experience]
    certifications: list[str]
    awards: list[Award] = Field(default_factory=list)
    essay: list[PostingEssayItem]
    portfolio: Optional[ProfilePortfolioData] = None

class PostingAnalysisRequestedEvent(EventEnvelope[PostingAnalysisRequestedData]):
    event_type: Literal[EventType.POSTING_ANALYSIS_REQUESTED]

# Response Data (AI -> Spring)
class PostingAnalysisError(BaseModel):
    stage: Literal["PROFILE_SAVE", "PORTFOLIO_DOWNLOAD", "PORTFOLIO_ANALYSIS", "JD_ANALYSIS", "ANALYSIS"]
    code: Literal["S3_DOWNLOAD_FAILED", "LLM_UNAVAILABLE", "DB_ERROR", "INTERNAL"]

class RequirementCoverage(BaseModel):
    requirement_id: str
    kind: Literal["REQUIRED", "PREFERRED"]
    text: str
    # NOT_EVIDENCED는 "역량 없음"이 아니라 "서류에서 근거를 찾지 못함"이다.
    status: Literal["MET", "PARTIAL", "NOT_EVIDENCED"]
    sources: List[Literal["RESUME", "ESSAY", "PORTFOLIO"]] = Field(default_factory=list)

class PostingAnalysisCompletedData(BaseModel):
    applicant_id: int
    posting_public_id: UUID
    submission_version: int = Field(ge=1)
    outcome: Literal["SUCCEEDED", "FAILED"]
    # A FAILED result carries only `error`; the analysis fields are null or empty.
    error: Optional[PostingAnalysisError] = None
    jd_status: Optional[Literal["OK", "INSUFFICIENT"]] = None
    job: Optional[str] = None
    role: Optional[str] = None
    skill_tags: Optional[List[str]] = None
    portfolio_status: Optional[Literal["pdf", "none", "unavailable"]] = None
    # Only with portfolio_status="unavailable": why the file could not be read.
    portfolio_issue: Optional[PortfolioIssue] = None
    # Filled only when jd_status is OK.
    requirement_coverage: List[RequirementCoverage] = Field(default_factory=list)

class PostingAnalysisCompletedEvent(EventEnvelope[PostingAnalysisCompletedData]):
    event_type: Literal[EventType.POSTING_ANALYSIS_COMPLETED]

# endregion

# region 매칭 요청 및 결과

class MatchingRequestedData(BaseModel):
    company_id: int
    jd_id: int
    required_skills: List[str]
    requirements: str
    competency_priorities: List[Dict[str, Any]]
    trait_priorities: List[Dict[str, Any]]

class MatchingRequestedEvent(EventEnvelope[MatchingRequestedData]):
    event_type: Literal[EventType.MATCHING_REQUESTED]

class MatchResultItem(BaseModel):
    applicant_id: int
    skill_score: float
    culture_score: float
    final_score: float
    reason: str

class MatchingCompletedData(BaseModel):
    jd_id: int
    matches: List[MatchResultItem]

class MatchingCompletedEvent(EventEnvelope[MatchingCompletedData]):
    event_type: Literal[EventType.MATCHING_COMPLETED]

# endregion

RequestEventUnion = Annotated[
    Union[
        ApplicantProfileCreatedEvent,
        ApplicantProfileChangedEvent,
        JDAnalysisRequestedEvent,
        ApplicantAnalysisRequestedEvent,
        MatchingRequestedEvent,
        InterviewQuestionRequestedEvent,
        InterviewTranscriptSaveRequestedEvent,
        InterviewReportRequestedEvent,
        PostingJdAnalysisRequestedEvent,
        PostingAnalysisRequestedEvent,
        ApplicantProfileSyncCompletedEvent,
        JDAnalysisCompletedEvent,
        ApplicantAnalysisCompletedEvent,
        MatchingCompletedEvent,
        InterviewQuestionGeneratedEvent,
        InterviewTranscriptSavedEvent,
        InterviewReportCompletedEvent,
        PostingJdAnalysisCompletedEvent,
        PostingAnalysisCompletedEvent,
    ],
    Field(discriminator='event_type') # event_type 필드를 기준으로 모델을 자동 선택
]

# TypeAdapter를 사용해 JSON 파싱을 한 번에 처리하는 파서 객체 생성
EventParser = TypeAdapter(RequestEventUnion)
