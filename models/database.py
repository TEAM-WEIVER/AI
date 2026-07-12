from sqlalchemy import Column, Integer, String, Text, DateTime, func, ForeignKey, UniqueConstraint
from database import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

class UserEmbedding(Base):
    __tablename__ = "user_embeddings"

    embedding_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    user_name = Column(String, nullable=True)
    education = Column(Text)
    experiences = Column(Text)
    certifications = Column(Text)
    original_text = Column(Text, nullable=True)
    embedding = Column(Vector(768), nullable=False) 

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
    __tablename__ = "applicant_profiles"
    __table_args__ = (
        UniqueConstraint("applicant_id", name="uq_applicant_profile"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    applicant_id = Column(Integer, nullable=False, index=True)
    applicant_name = Column(String, nullable=True)
    educations = Column(JSONB, nullable=False, default=list)
    experiences = Column(JSONB, nullable=False, default=list)
    certifications = Column(JSONB, nullable=False, default=list)
    essays = Column(JSONB, nullable=False, default=list)
    original_text = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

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
    created_at = Column(DateTime(timezone=True), server_default=func.now())
