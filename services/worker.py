import asyncio
import numpy as np
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy import select, text, func, desc
from sqlalchemy.dialects.postgresql import insert
from langchain_text_splitters import RecursiveCharacterTextSplitter

from models.schemas import Essay, InterviewData, UserProfile
from models.extract import ExtractionResult
from models.database import UserEmbedding, UserSkillKeyword
from modules.extract import InterviewExtractionModule, SkillKeywordExtractionModule
from modules.embedding import Embedding
from modules.normalize import normalize


# 1. 스킬핏 임베딩 계산 함수 (CPU Bound -> Thread로 보냄)
def calculate_skill_embedding(experiences: str, essays: list[Essay], skill_interview: InterviewData):
    essays_text = " ".join([f"Q: {essay.question}\nA: {essay.answer}" for essay in essays])
    interview_text = " ".join([f"Q: {turn.question}\nA: {turn.answer}" for turn in skill_interview.turns])
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    master_text = f"{experiences}\n\n{essays_text}\n\n{interview_text}"
    chunks = splitter.split_text(master_text)
    
    chunk_vectors = Embedding.model.encode(chunks) 
    representative_vector = np.mean(chunk_vectors, axis=0)
    return master_text, representative_vector.tolist()

# 2. 컬처핏 분석 및 임베딩 계산 함수 (I/O Bound + CPU Bound)
async def calculate_culture_embedding(culture_interview: InterviewData):
    culture_question = " ".join([turn.question for turn in culture_interview.turns])
    culture_answer = " ".join([turn.answer for turn in culture_interview.turns])
    
    result = await asyncio.to_thread(
        InterviewExtractionModule.culture, 
        question=culture_question, 
        answer=culture_answer
    )

    # Schwartz 임베딩 생성
    embedding = await asyncio.to_thread(Embedding.schwartz_embedding, result)
    
    return culture_answer, embedding.tolist(), result

def insert_user_resume(user_profile: UserProfile, user_name: str, db: Session):
    db_embedding = UserEmbedding(
        user_id=user_profile.user_id,
        user_name=user_name,
        education=user_profile.education,
        experiences=user_profile.experiences,
        certifications=user_profile.certifications
    )
    db.add(db_embedding)
    db.commit()
    return True

def update_user_resume(user_profile: UserProfile, user_name: str, db: Session):
    # 1. 기존 레코드 조회
    # user_id가 Primary Key는 아니지만, Unique하게 관리된다고 가정합니다.
    existing_record = db.execute(
        select(UserEmbedding)
        .where(UserEmbedding.user_id == user_profile.user_id)
    ).scalar_one_or_none()
    
    # 2. 로직 분기: UPDATE 또는 INSERT
    if existing_record:
        # 🟢 UPDATE 로직: 기존 객체의 속성을 변경
        print(f"User ID {user_profile.user_id}: 기존 레코드를 업데이트합니다.")
        
        existing_record.user_name = user_name
        existing_record.education = user_profile.education
        existing_record.experiences = user_profile.experiences
        existing_record.certifications = user_profile.certifications
    db.commit()
    return True

def extract_skill_keywords(user_id: int, interview_data: InterviewData, SessionLocal: sessionmaker):
    db = SessionLocal()
    try:
        user_provided_tags = []
        tags = []
        all_skill_data_for_upsert = []
        for turn in interview_data.turns:
            keywords = SkillKeywordExtractionModule.forward(question=turn.question, answer=turn.answer)
            canonical_tags, searchable_index_tags = normalize.IT_skills(keywords)
            for tag in searchable_index_tags:
                    all_skill_data_for_upsert.append({
                        "user_id": user_id,
                        "skill_tag": tag
                    })
            user_provided_tags.extend(canonical_tags)
            tags.extend(searchable_index_tags)

        if all_skill_data_for_upsert:
            unique_skill_data = list({(d['user_id'], d['skill_tag']): d for d in all_skill_data_for_upsert}.values())
            
            insert_stmt = insert(UserSkillKeyword).values(unique_skill_data)

            # ON CONFLICT DO NOTHING (고유 키 충돌 시 무시) 적용
            on_conflict_stmt = insert_stmt.on_conflict_do_nothing(
                index_elements=['user_id', 'skill_tag'] 
            )
            
            # 3. DB 실행
            db.execute(on_conflict_stmt)
        
        db.commit()
        return user_provided_tags, tags
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
