from sqlalchemy import Column, Integer, String, Text, DateTime, func, ForeignKey
from database import Base, BackendBase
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

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    skill_tag = Column(String, nullable=False, index=True)

# class CultureFitAnalysis(BackendBase):
#     __tablename__ = "culture_fit_analysis"
    
#     analysis_id = Column(BigInt, primary_key=True, autoincrement=True)
#     user_id = Column(BigInt, nullable=False, unique=True)
    
#     achievement = Column(Float)
#     benevolence = Column(Float)
#     conformity = Column(Float)
#     hedonism = Column(Float)
#     power = Column(Float)
#     security = Column(Float)
#     self_direction = Column(Float)
#     stimulation = Column(Float)
#     tradition = Column(Float)
#     universalism = Column(Float)
