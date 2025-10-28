from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from models.extract import ExtractionResult
from models.evaluation import EvalRequest, EvalResponse
from models.schemas import *
from models.database import UserEmbedding, CompanyEmbedding, UserCulturefitEmbedding
from modules.extract import ResumeExtractionModule, InterviewExtractionModule
from modules.evaluation import EvalModule
from modules.embedding import Embedding
from modules.search import SoftMatch
from modules.hardfilter import HardFilter
from modules.interview import Interview
from services.softmatch import *
from database import get_db
from dependency import get_eval_service, get_notification_service
router = APIRouter()

@router.post("/extract_resume",
    response_model=ResumeResponse, 
    summary="이력서 정보 추출",
    description="""
    사용자가 이력서 원본 텍스트를 전송하면,
    AI 모델을 통해 주요 정보를 분석하고 구조화된 JSON으로 반환합니다.
    """,
    tags=["이력서 분석"]
)
def extract_resume(req: ResumeRequest, db: Session = Depends(get_db)):
    result = ResumeExtractionModule.forward(req.resume)
    insert_user_resume(result,req.user_id,req.user_name,db)
    response = ResumeResponse(user_id=req.user_id,user_name=req.user_name,result=result)
    return response

@router.post(
    "/extract_culturefit_essay",
    response_model=CultureFitResponse,
    summary="자소서 기반 컬처핏 추출 및 저장",
    description="""
    사용자의 자소서 문항(질문+답변)을 받아 컬처핏을 분석합니다.
    \n- Schwartz 가치관 기반으로 분석 결과를 임베딩합니다.
    \n- 분석 결과와 임베딩 벡터를 DB에 저장합니다.
    \n- 사용자 ID, 이름, 분석 결과를 반환합니다.
    """,
    tags=["컬처핏 분석"]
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

@router.post("/match",
    summary="AI 면접 후 최종 직무 매칭",
    description="""
    면접이 종료된 사용자의 데이터를 기반으로 최종 직무 매칭을 실행합니다.
    1. Soft Match로 1차 필터링(유사도 기반)을 수행합니다.
    2. Hard Filter(학력, 경력, 자격증)로 2차 필터링을 수행합니다.
    3. 최종 매칭된 직무 리스트를 반환합니다.
    """,
    responses={
        200: {
            "description": "매칭 성공",
            "model": List[MatchResponse]
        },
        404: {
            "description": "매칭 에러",
            "model": MatchErrorResponse
        }
    },
    tags=["A.I. 매칭"]
)
def test_match(req:MatchRequest, db: Session = Depends(get_db)):
    RV = make_RV(db, req.user_id)
    if RV is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No embeddings found for the given user_id."
        )
    SM = SoftMatch(user_id=req.user_id, RV=RV, db=db)
    results = SM.run()
    HF = HardFilter(results, req.education, req.experiences, req.certifications, db)
    final_results = HF.run()
    return final_results

@router.post("/interview", 
    response_model=InterviewResponse,
    summary="AI 면접 실시간 응답 처리",
    description="""
    사용자의 면접 답변을 받고, 다음 면접 질문을 생성합니다.
    \n- `state` 값에 따라 면접의 시작, 진행, 종료 상태를 관리합니다.
    \n백그라운드 태스크로 면접 답변 분석합니다.
    """,
    tags=["A.I. 면접 진행"]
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
    response, evaluation_task = IM.manager(req.interview_history, req.state)
    if evaluation_task:
        background_tasks.add_task(
                run_evaluation, 
                evaluation_task,
                req.user_id,
                req.user_name,
                eval_service,
                notification_service,
                req.session_id,
                response.state,
                db
            )
    return response