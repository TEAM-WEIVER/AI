from fastapi import APIRouter, Depends, HTTPException
import asyncio
from sqlalchemy.orm import Session

from models.schemas import *
from models.database import UserEmbedding, UserCulturefitEmbedding
from modules.extract import ResumeExtractionModule, InterviewExtractionModule
from modules.evaluation import EvalModule
from modules.evaluation_state import EvaluationIncompleteError, require_complete_evaluation
from modules.embedding import Embedding
from modules.interview import Interview
from services.worker import *
from database import get_db, get_db_session_maker
from dependency import get_eval_service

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
    update_user_resume(req.user_profile,req.user_name,db)
    response = ResumeResponse(user_id=req.user_profile.user_id,user_name=req.user_name)
    return response

# @router.post("/extract_culturefit/essay",
#     response_model=CultureFitResponse,
#     summary="자소서 기반 컬처핏 추출 및 저장",
#     description="""
#     사용자의 자소서 문항(질문+답변)을 받아 컬처핏을 분석합니다.
#     \n- Schwartz 가치관 기반으로 분석 결과를 임베딩합니다.
#     \n- 분석 결과와 임베딩 벡터를 DB에 저장합니다.
#     \n- 사용자 ID, 이름, 분석 결과를 반환합니다.
#     """,
# )
# async def extract_interview_culturefit(req: ExtractRequest, db: Session = Depends(get_db)):
#     culture_text, culture_vector, culture_result = await calculate_culture_embedding(req.culture_interview)
#     culture_db_entry = UserCulturefitEmbedding(
#         user_id=req.user_id,
#         user_name=req.user_name,
#         original_text=culture_text,
#         embedding=culture_vector
#     )
#     db.add(culture_db_entry)

#     db.commit()
#     return {
#         "user_id": req.user_id,
#         "user_name": req.user_name,
#         "embedding": culture_vector,
#         "cultruefit_result": culture_result
#     }

@router.post("/extract_skills/essay",
    response_model=ExtractEssayResponse,
    summary="자소서 기반 스킬 키워드 추출",
    description="""
    사용자의 자소서 문항(질문+답변)을 받아 주요 스킬 키워드를 추출합니다.
    \n- 추출된 스킬 키워드 리스트를 반환합니다.
    """,
)
def extract_skills_from_essay(req: ExtractEssayRequest, SessionLocal = Depends(get_db_session_maker)):
    user_provided_tags, tags = extract_skill_keywords(
        req.user_id, 
        InterviewData(turns=[Turn(question=e.question, answer=e.answer) for e in req.essay]), 
        SessionLocal
    )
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
    db: Session = Depends(get_db)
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
    response = await IM.manager(req.interview_history, req.state, req.last_question_code)

    return response

# 지원자 인터뷰 결과 저장
@router.post("/insert/interview_result",
    response_model=InsertInterviewResultResponse,
    summary="AI 인터뷰 내용 저장",
    description="""
    구직자의 프로필 및 자소서, 기술 면접 내용을 받아 임베딩해 벡터DB에 저장합니다.
    \n 인성 면접 내용을 받아 구직자의 문화 가치관을 벡터DB에 저장합니다.
    \n 추출된 문화 가치관을 반환합니다.
    """,
)
async def insert_interview_result(req: InsertInterviewResultRequest, db: Session = Depends(get_db)):
    try:
        skill_task = asyncio.to_thread(
            calculate_skill_embedding,
            req.user_profile.experiences,
            req.essays,
            req.skill_interview
        )
        culture_task = calculate_culture_embedding(req.culture_interview)

        (skill_text, skill_vector), (culture_text, culture_vector, culture_result) = await asyncio.gather(
            skill_task, 
            culture_task
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")

    try:
        # 1. 스킬핏 객체 생성
        skill_db_entry = UserEmbedding(
            user_id=req.user_profile.user_id,
            user_name=req.user_name,
            original_text=skill_text,
            embedding=skill_vector,
            category="skill",
        )
        db.add(skill_db_entry)

        # 2. 컬처핏 객체 생성
        culture_db_entry = UserCulturefitEmbedding(
            user_id=req.user_profile.user_id,
            user_name=req.user_name,
            original_text=culture_text,
            embedding=culture_vector
        )
        db.add(culture_db_entry)

        db.commit()
        
    except Exception as e:
        db.rollback() # DB 저장 실패 시 되돌리기
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    
    # 컬처 유형 분석
    try:
        culture_axis = calculate_culture_axis(culture_result)
    except Exception as e:
        raise HTTPException(status_code=501, detail=f"Culture fit Axis error: {str(e)}")

    return {
        "user_id": req.user_profile.user_id,
        "extracted_culturefit": culture_result,
        "culture_axis": culture_axis
    }

# 지원자 분석
@router.post("/evaluate_interview",
    response_model=EvaluationResponse,
    summary="면접 답변 평가",
    description="""
    사용자의 면접 답변 데이터를 받아 평가를 수행합니다.
    \n- 각 답변에 대한 분석 결과와 기술 면접에서 추출한 스킬 키워드를 반환합니다.
    """,
)
async def evaluate_interview(
    req: EvaluationRequest,
    eval_service: EvalModule = Depends(get_eval_service),
    SessionLocal = Depends(get_db_session_maker)
):
    # 스킬 키워드 추출
    task_keywords = asyncio.to_thread(extract_skill_keywords, req.user_id, req.skill_interview, SessionLocal)  
    task_evaluation = eval_service.run(req.skill_interview)  
    results = await asyncio.gather(task_keywords, task_evaluation)
    user_provided_tags, tags = results[0]
    response = results[1]
    try:
        require_complete_evaluation(response, len(req.skill_interview.turns))
    except EvaluationIncompleteError:
        raise HTTPException(503, "Interview evaluation is incomplete. Please retry later.") from None

    return {
        "user_id": req.user_id,
        "user_name": req.user_name,
        "skill_tags": tags,
        "user_provided_tags": user_provided_tags,
        "evaluation": response.model_dump()
    }
