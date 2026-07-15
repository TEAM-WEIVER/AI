from fastapi import APIRouter, Depends
import re
from sqlalchemy import select

from models.database import ApplicantProfile, UserEmbedding, UserCulturefitEmbedding
from models.debug_sehemas import InsertInterviewResultRequest
from services.dynamoDB import *
from services.worker import *
from database import get_db, get_db_session_maker

# 목업데이터 시뮬레이션 API
router = APIRouter(
    prefix="/simulate",
    tags=["시뮬레이션 API"],
)

@router.post("/extract_culturefit_skillkeyword")
async def insert_skill_interview_result(interview_id: str, db=Depends(get_db), SessionLocal = Depends(get_db_session_maker)):
    interview_logs, user_email = query_interview_logs(interview_id)
    skill_interview = interview_logs['TECHNICAL']
    culture_interview = interview_logs['PERSONALITY']
    culture_text, culture_vector, culture_result = await calculate_culture_embedding(culture_interview)
    
    match = re.search(r'user(\d+)', user_email)

    if match:
        # 캡처된 그룹(숫자 문자열)을 가져옵니다.
        number_str = match.group(1)
        
        # 문자열을 정수(int)로 변환합니다.
        user_id = int(number_str)

    stmt = select(UserEmbedding.user_name).where(UserEmbedding.user_id == user_id)
    user_name = db.scalar(stmt)

    culture_db_entry = UserCulturefitEmbedding(
        user_id=user_id,
        user_name=user_name,
        original_text=culture_text,
        embedding=culture_vector
    )
    db.add(culture_db_entry)

    db.commit()

    user_provided_tags, tags = extract_skill_keywords(
        user_id, 
        skill_interview, 
        SessionLocal
    )
    return {
        "user_id": user_id,
        "user_name": user_name,
        "embedding": culture_vector,
        "tags": tags
    }

@router.patch("/insert_interview_result/{interview_id}")
def insert_culture_interview_result(interview_id: str, req:InsertInterviewResultRequest, db=Depends(get_db), SessionLocal = Depends(get_db_session_maker)):
    interview_logs, user_email = query_interview_logs(interview_id)
    skill_interview = interview_logs['TECHNICAL']

    match = re.search(r'user(\d+)', user_email)

    if match:
        # 캡처된 그룹(숫자 문자열)을 가져옵니다.
        number_str = match.group(1)
        
        # 문자열을 정수(int)로 변환합니다.
        user_id = int(number_str)
    
    stmt = select(ApplicantProfile).where(ApplicantProfile.applicant_id == user_id)
    profile = db.execute(stmt).scalar_one_or_none()
    user_name = profile.applicant_name if profile else None
    experiences = _experience_text(profile.experiences if profile else [])

    skill_text, skill_vector = calculate_skill_embedding(experiences,req.essays,skill_interview)

    existing_record = db.execute(
        select(UserEmbedding)
        .where(UserEmbedding.user_id == req.user_profile.user_id)
    ).scalars().first()

    if existing_record:
        print(f"User ID {req.user_profile.user_id}: 기존 임베딩 레코드를 업데이트합니다.")
        existing_record.original_text = skill_text
        existing_record.embedding = skill_vector

    db.commit()
    return {
        "user_id": req.user_profile.user_id,
        "user_name": req.user_name
    }


def _experience_text(experiences: list[dict]) -> str:
    return "\n".join(
        " ".join(
            str(value)
            for value in [
                item.get("text"),
                item.get("experience_name"),
                item.get("position_title"),
                item.get("employment_type"),
                item.get("start_date"),
                item.get("end_date"),
                item.get("responsibilities"),
            ]
            if value
        )
        for item in experiences
    )
