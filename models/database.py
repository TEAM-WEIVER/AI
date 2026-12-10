from sqlalchemy import Column, Integer, String, Text, DateTime, func, ForeignKey, UniqueConstraint, CheckConstraint, JSON
from database import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import relationship, validates

class UserEmbedding(Base):
    __tablename__ = "user_embeddings"

    embedding_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    user_name = Column(String(50), nullable=True)
    original_text = Column(Text, nullable=True)
    embedding = Column(Vector(768), nullable=False) 
    category = Column(String(255), nullable=True)

class CompanyEmbedding(Base):
    __tablename__ = "company_embeddings"

    embedding_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, nullable=False, index=True)
    company_name = Column(String, nullable=True)
    jd_id = Column(Integer, nullable=True)
    title = Column(String, nullable=True)
    original_text = Column(Text, nullable=True)
    embedding = Column(Vector(768), nullable=False)
    requirements = Column(Text, nullable=False)

class UserCulturefitEmbedding(Base):
    __tablename__ = "user_culturefit_embeddings"

    embedding_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    user_name = Column(String, nullable=True)
    original_text = Column(Text, nullable=True)
    embedding = Column(Vector(10), nullable=False) 

class CompanyCulturefitEmbedding(Base):
    __tablename__ = "company_culturefit_embeddings"

    embedding_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, nullable=False, index=True)
    company_name = Column(String, nullable=True)
    original_text = Column(Text, nullable=True)
    embedding = Column(Vector(10), nullable=False)

class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=True)
    external_session_id = Column(String(64), nullable=True, unique=True)
    portfolio_context = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    interviews = relationship("InterviewRecord", back_populates="session")

class InterviewRecord(Base):
    __tablename__ = "interviews"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("interview_sessions.id"), index=True, nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    analysis = Column(JSONB)    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    session = relationship("InterviewSession", back_populates="interviews")

class UserSkillKeyword(Base):
    __tablename__ = "user_skill_keywords"
    __table_args__ = (
        UniqueConstraint("user_id", "skill_tag", name="uq_user_skill_keyword"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    skill_tag = Column(String, nullable=False, index=True)

class ApplicantProfile(Base):
    __tablename__ = "user_essays"

    applicant_id = Column(Integer, primary_key=True, index=True)
    applicant_name = Column(String(50), nullable=True)
    educations = Column(JSONB, nullable=False, default=list)
    experiences = Column(JSONB, nullable=False, default=list)
    certifications = Column(JSONB, nullable=False, default=list)
    essays = Column(JSONB, nullable=False, default=list)
    awards = Column(JSONB, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class InterviewQuestion(Base):
    __tablename__ = "interview_questions"
    __table_args__ = (
        UniqueConstraint("interview_session_id", "sequence", name="uq_question_step"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    interview_session_id = Column(String, nullable=False, index=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    question_code = Column(String, nullable=False)
    question = Column(Text, nullable=False)
    request_event_id = Column(String, nullable=False)
    source_context = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class InterviewTranscript(Base):
    __tablename__ = "interview_transcripts"
    __table_args__ = (
        UniqueConstraint("interview_session_id", name="uq_transcript_session"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    interview_session_id = Column(String, nullable=False, index=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    skill_interview = Column(JSONB, nullable=False)
    culture_interview = Column(JSONB, nullable=False)
    culture_result = Column(JSONB, nullable=True)
    evaluation_progress = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class InterviewReport(Base):
    __tablename__ = "interview_reports"
    __table_args__ = (
        UniqueConstraint("interview_session_id", name="uq_report_session_ai"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    interview_session_id = Column(String, nullable=False, index=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    applicant_name = Column(String, nullable=True)
    skill_tags = Column(JSONB, nullable=False, default=list)
    user_provided_tags = Column(JSONB, nullable=False, default=list)
    evaluation = Column(JSONB, nullable=False)
    request_event_id = Column(String, nullable=False)
    context_snapshot = Column(JSONB, nullable=True)
    culture_result = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


_PORTFOLIO_JSON = JSON().with_variant(JSONB, "postgresql")
_PORTFOLIO_PAGES = JSON().with_variant(ARRAY(Integer), "postgresql")


class ApplicantAnalysisState(Base):
    __tablename__ = "applicant_analysis_states"
    __table_args__ = (
        CheckConstraint("portfolio_status IN ('pdf','none','unavailable')", name="ck_analysis_portfolio_status"),
        CheckConstraint("portfolio_issue IS NULL OR (portfolio_status = 'unavailable' AND portfolio_issue IN "
                        "('encrypted','too_many_pages','text_too_long','no_text','unreadable'))",
                        name="ck_analysis_portfolio_issue"),
        CheckConstraint("submission_version >= 1", name="ck_analysis_submission_version"),
    )

    applicant_id = Column(Integer, ForeignKey("user_essays.applicant_id"), primary_key=True)
    submission_version = Column(Integer, nullable=False)
    request_event_id = Column(String, nullable=False)
    request_occurred_at = Column(DateTime(timezone=True), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    portfolio_status = Column(String(20), nullable=False)
    portfolio_issue = Column(String(20), nullable=True)
    portfolio_file = Column(_PORTFOLIO_JSON, nullable=True)
    document = Column(_PORTFOLIO_JSON, nullable=True)
    completed_result = Column(_PORTFOLIO_JSON, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PostingJdAnalysis(Base):
    """Latest structured analysis of one pasted job posting (WEI-16 ①) and its contract reply."""
    __tablename__ = "posting_jd_analyses"
    __table_args__ = (
        CheckConstraint("jd_status IN ('OK','INSUFFICIENT')", name="ck_posting_jd_status"),
    )

    posting_public_id = Column(String(36), primary_key=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    request_event_id = Column(String, nullable=False)
    request_occurred_at = Column(DateTime(timezone=True), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    jd_status = Column(String(20), nullable=False)
    # Internal analysis: requirement quotes (grounding evidence) stay here and are not sent.
    analysis = Column(_PORTFOLIO_JSON, nullable=False)
    completed_result = Column(_PORTFOLIO_JSON, nullable=False)
    analyzer_version = Column(String(120), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PostingAnalysis(Base):
    """Latest cross analysis of one applicant's submission for a posting (WEI-16 ②) and its contract reply."""
    __tablename__ = "posting_analyses"
    __table_args__ = (
        CheckConstraint("jd_status IN ('OK','INSUFFICIENT')", name="ck_posting_analysis_jd_status"),
        CheckConstraint("portfolio_status IN ('pdf','none','unavailable')",
                        name="ck_posting_analysis_portfolio_status"),
    )

    posting_public_id = Column(String(36), primary_key=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    # Orders submissions of one posting; a lower version than the stored one is stale.
    submission_version = Column(Integer, nullable=False)
    request_event_id = Column(String, nullable=False)
    request_occurred_at = Column(DateTime(timezone=True), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    jd_input_sha256 = Column(String(64), nullable=False)
    jd_status = Column(String(20), nullable=False)
    portfolio_status = Column(String(20), nullable=False)
    portfolio_issue = Column(String(30), nullable=True)
    documents = Column(_PORTFOLIO_JSON, nullable=False)
    coverage = Column(_PORTFOLIO_JSON, nullable=False)
    interview_focus = Column(_PORTFOLIO_JSON, nullable=False)
    portfolio_projects = Column(_PORTFOLIO_JSON, nullable=False)
    skill_tags = Column(_PORTFOLIO_JSON, nullable=False)
    completed_result = Column(_PORTFOLIO_JSON, nullable=False)
    analyzer_version = Column(String(120), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PortfolioGroup(Base):
    __tablename__ = "portfolio_groups"
    __table_args__ = (
        CheckConstraint("group_type IN ('project','unassigned')", name="ck_portfolio_group_type"),
        CheckConstraint("array_ndims(source_pages) = 1 AND cardinality(source_pages) BETWEEN 1 AND 30 "
                        "AND array_position(source_pages, NULL) IS NULL "
                        "AND 1 <= ALL(source_pages) AND 30 >= ALL(source_pages)",
                        name="ck_portfolio_page_numbers").ddl_if(dialect="postgresql"),
    )

    id = Column(String(36), primary_key=True)
    applicant_id = Column(Integer, ForeignKey("user_essays.applicant_id"), nullable=False, index=True)
    group_type = Column(String(20), nullable=False)
    title = Column(String(120), nullable=False)
    content = Column(Text, nullable=False)
    source_pages = Column(_PORTFOLIO_PAGES, nullable=False)
    file_key = Column(Text, nullable=True)
    # Reserved for already-created DBs; the direct generator stores [] only.
    appeal_points = Column(_PORTFOLIO_JSON, nullable=False, default=list)
    # Delivery identifiers prevent duplicate or older events replacing newer data.
    request_event_id = Column(String, nullable=False, index=True)
    # NULL only for migrated prototype rows whose event time was not stored.
    request_occurred_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    @validates("source_pages")
    def validate_source_pages(self, name, value):
        if (not isinstance(value, list) or not value or len(value) > 30
                or any(type(n) is not int or not 1 <= n <= 30 for n in value)
                or value != sorted(set(value))):
            raise ValueError("source_pages must contain sorted unique page numbers between 1 and 30.")
        return list(value)


class PortfolioStarterQuestion(Base):
    __tablename__ = "portfolio_starter_questions"
    __table_args__ = (
        UniqueConstraint("group_id", name="uq_starter_per_group"),
        CheckConstraint("purpose IN ('rationale','knowing_use','depth','tradeoff')", name="ck_group_starter_purpose"),
        CheckConstraint("length(question) BETWEEN 1 AND 140", name="ck_group_starter_question_length"),
    )

    id = Column(String(36), primary_key=True)
    group_id = Column(String(36), ForeignKey("portfolio_groups.id", ondelete="CASCADE"), nullable=False)
    question = Column(String(140), nullable=False)
    purpose = Column(String(20), nullable=False)
    selection_reason = Column(_PORTFOLIO_JSON, nullable=False, default=dict)
    evidence = Column(_PORTFOLIO_JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
