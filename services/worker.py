import asyncio
import numpy as np
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy import select
from langchain_text_splitters import RecursiveCharacterTextSplitter

from models.schemas import Essay, InterviewData, UserProfile
from models.extract import ExtractionCultureResult
from models.database import ApplicantProfile, UserEmbedding, UserSkillKeyword
from modules.extract import InterviewExtractionModule, SkillKeywordExtractionModule
from modules.embedding import Embedding
from modules.normalize import normalize


# 1. 스킬핏 임베딩 계산 함수
def calculate_skill_embedding(experiences: str, essays: list[Essay], skill_interview: InterviewData):
    essays_text = " ".join([f"Q: {essay.question}\nA: {essay.answer}" for essay in essays])
    interview_text = " ".join([f"Q: {turn.question}\nA: {turn.answer}" for turn in skill_interview.turns])
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    master_text = f"{experiences}\n\n{essays_text}\n\n{interview_text}"
    chunks = splitter.split_text(master_text)
    
    chunk_vectors = Embedding.model.encode(chunks) 
    representative_vector = np.mean(chunk_vectors, axis=0)
    return master_text, representative_vector.tolist()

# 2. 컬처핏 분석 및 임베딩 계산 함수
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

# 컬처핏 유형 좌표화 계산 함수
def calculate_culture_axis(culture_result: ExtractionCultureResult) -> dict:
    raw_scores = culture_result.model_dump()
    
    # 1. 중심화 : 응답 편향 제거
    mean_score = sum(raw_scores.values()) / len(raw_scores)
    centered = {k: v - mean_score for k, v in raw_scores.items()}
    
    # 2. 4대 가치군 점수 산출
    # A군 (자율·혁신)
    score_a = (centered["자기방향"] + centered["자극"]) / 2.0
    
    # B군 (성과·영향)
    score_b = (centered["성취"] + centered["권력"] + centered["쾌락"]) / 3.0
    
    # C군 (안정·질서)
    score_c = (centered["안전"] + centered["순응"] + centered["전통"]) / 3.0
    
    # D군 (관계·공동체)
    score_d = (centered["호의"] + centered["보편주의"]) / 2.0

    # 3. 최종 축(Axis) 좌표 도출
    x_axis = score_a - score_c
    y_axis = score_b - score_d

    return {
        "x_axis": round(x_axis, 4), 
        "y_axis": round(y_axis, 4)
    }

def insert_user_resume(user_profile: UserProfile, user_name: str, db: Session):
    original_text = "\n".join(
        part for part in [
            user_profile.education or "",
            user_profile.experiences or "",
            user_profile.certifications or "",
        ]
        if part
    ) or f"{user_name} profile"
    embedding = Embedding.model.encode(original_text, convert_to_numpy=True).tolist()

    profile = ApplicantProfile(
        applicant_id=user_profile.user_id,
        applicant_name=user_name,
        educations=_json_text_items(user_profile.education),
        experiences=_json_text_items(user_profile.experiences),
        certifications=_string_list(user_profile.certifications),
        essays=[],
    )
    db.add(profile)

    db_embedding = UserEmbedding(
        user_id=user_profile.user_id,
        user_name=user_name,
        original_text=original_text,
        embedding=embedding,
        category="profile",
    )
    db.add(db_embedding)
    db.commit()
    return True

def update_user_resume(user_profile: UserProfile, user_name: str, db: Session):
    profile = db.execute(
        select(ApplicantProfile)
        .where(ApplicantProfile.applicant_id == user_profile.user_id)
    ).scalar_one_or_none()

    if profile:
        print(f"User ID {user_profile.user_id}: 기존 레코드를 업데이트합니다.")
        profile.applicant_name = user_name
        profile.educations = _json_text_items(user_profile.education)
        profile.experiences = _json_text_items(user_profile.experiences)
        profile.certifications = _string_list(user_profile.certifications)
    else:
        insert_user_resume(user_profile, user_name, db)
        return True

    original_text = "\n".join(
        part for part in [
            user_profile.education or "",
            user_profile.experiences or "",
            user_profile.certifications or "",
        ]
        if part
    ) or f"{user_name} profile"
    embedding = Embedding.model.encode(original_text, convert_to_numpy=True).tolist()
    embedding_record = db.execute(
        select(UserEmbedding)
        .where(
            UserEmbedding.user_id == user_profile.user_id,
            UserEmbedding.category == "profile",
        )
    ).scalar_one_or_none()

    if embedding_record is None:
        embedding_record = UserEmbedding(user_id=user_profile.user_id, category="profile")
        db.add(embedding_record)

    embedding_record.user_name = user_name
    embedding_record.original_text = original_text
    embedding_record.embedding = embedding

    db.commit()
    return True


def _json_text_items(value: str | None) -> list[dict]:
    return [{"text": value}] if value else []


def _string_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]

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
            # 대소문자만 다른 태그는 같은 태그로 보고 다시 넣지 않는다.
            seen = {
                tag.lower()
                for tag in db.execute(
                    select(UserSkillKeyword.skill_tag)
                    .where(UserSkillKeyword.user_id == user_id)
                ).scalars().all()
            }
            new_rows = []
            for item in all_skill_data_for_upsert:
                if item["skill_tag"].lower() not in seen:
                    seen.add(item["skill_tag"].lower())
                    new_rows.append(UserSkillKeyword(user_id=item["user_id"], skill_tag=item["skill_tag"]))
            db.add_all(new_rows)
        
        db.commit()
        return user_provided_tags, tags
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
