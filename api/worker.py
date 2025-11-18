import json
from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from collections import defaultdict

from models.extract import ExtractionResult
from models.evaluation import EvalRequest, EvalResponse
from models.schemas import *
from models.database import UserEmbedding, CompanyEmbedding, UserCulturefitEmbedding, UserSkillKeyword
from modules.extract import ResumeExtractionModule, InterviewExtractionModule, SkillKeywordExtractionModule
from modules.evaluation import EvalModule
from modules.embedding import Embedding
from modules.interview import Interview
from modules.normalize import normalize
from services.softmatch import *
from database import get_db
from dependency import get_eval_service, get_notification_service
router = APIRouter(
    prefix="/worker",
    tags=["구직자용 API"],
)


@router.post("/extract_resume",
    response_model=ResumeResponse, 
    summary="이력서 정보 추출",
    description="""
    사용자가 이력서 원본 텍스트를 전송하면,
    AI 모델을 통해 주요 정보를 분석하고 구조화된 JSON으로 반환합니다.
    """,
)
def extract_resume(req: ResumeRequest, db: Session = Depends(get_db)):
    result = ResumeExtractionModule.forward(req.resume)
    insert_user_resume(result,req.user_id,req.user_name,db)
    response = ResumeResponse(user_id=req.user_id,user_name=req.user_name,result=result)
    return response

@router.post("/extract_culturefit/essay",
    response_model=CultureFitResponse,
    summary="자소서 기반 컬처핏 추출 및 저장",
    description="""
    사용자의 자소서 문항(질문+답변)을 받아 컬처핏을 분석합니다.
    \n- Schwartz 가치관 기반으로 분석 결과를 임베딩합니다.
    \n- 분석 결과와 임베딩 벡터를 DB에 저장합니다.
    \n- 사용자 ID, 이름, 분석 결과를 반환합니다.
    """,
)
def extract_interview_culturefit(req: ExtractRequest, db: Session = Depends(get_db)):
    result = InterviewExtractionModule.culture(question=req.question, answer=req.answer)

    embedding = Embedding.schwartz_embedding(result)
    db_embedding = UserCulturefitEmbedding(
        user_id=req.user_id,
        user_name=req.user_name,
        original_text=req.answer,
        embedding=embedding.tolist()
    )
    db.add(db_embedding)
    db.commit()
    db.refresh(db_embedding)
    return {
        "user_id": req.user_id,
        "user_name": req.user_name,
        "extracted_culturefit": result
    }

@router.post("/extract_skills/essay",
    response_model=ExtractEssayResponse,
    summary="자소서 기반 스킬 키워드 추출",
    description="""
    사용자의 자소서 문항(질문+답변)을 받아 주요 스킬 키워드를 추출합니다.
    \n- 추출된 스킬 키워드 리스트를 반환합니다.
    """,
)
def extract_skills_from_essay(req: ExtractEssayRequest, db: Session = Depends(get_db)):
    user_provided_tags = []
    tags = []
    for essay in req.essay:
        keywords = SkillKeywordExtractionModule.forward(question=essay.question, answer=essay.answer)
        canonical_tags, searchable_index_tags = normalize.IT_skills(keywords)
        embeddings_list = []
        for tag in searchable_index_tags:
            db_keyword = UserSkillKeyword(
                user_id=req.user_id,
                skill_tag=tag
            )
            embeddings_list.append(db_keyword)
        db.add_all(embeddings_list)
        db.commit()
        user_provided_tags.extend(canonical_tags)
        tags.extend(searchable_index_tags)

    return {
        "user_id": req.user_id,
        "user_provided_tags": user_provided_tags,
        "skill_tags": tags
    }

@router.post("/interview", 
    response_model=InterviewResponse,
    summary="AI 면접 실시간 응답 처리",
    description="""
    사용자의 면접 답변을 받고, 다음 면접 질문을 생성합니다.
    \n- `state` 값에 따라 면접의 시작, 진행, 종료 상태를 관리합니다.
    """,
)
async def interview(
    req:InterviewRequest, 
    background_tasks: BackgroundTasks, 
    db: Session = Depends(get_db),
    eval_service: EvalModule = Depends(get_eval_service),
    notification_service: NotificationService = Depends(get_notification_service)
):
    IM = Interview(
        db=db,
        session_id= req.session_id, 
        job=req.job,
        essays=req.essays,
        role=req.role, 
        name=req.user_name, 
        user_id=req.user_id
    )
    response = IM.manager(req.interview_history, req.state)

    return response