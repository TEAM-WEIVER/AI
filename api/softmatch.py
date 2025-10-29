import json
from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from collections import defaultdict

from models.extract import ExtractionResult
from models.evaluation import EvalRequest, EvalResponse
from models.schemas import *
from models.database import UserEmbedding, CompanyEmbedding, UserCulturefitEmbedding
from modules.extract import ResumeExtractionModule, InterviewExtractionModule
from modules.evaluation import EvalModule
from modules.embedding import Embedding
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

@router.post("/extract_culturefit_essay",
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

@router.post(
    "/results/user/{session_id}",
    response_model=FinalAnalysisResponse,
    summary="최종 분석 및 매칭 결과 조회",
    description="""
    사용자의 ID와 인터뷰 세션 ID를 기반으로 AI가 분석한 모든 결과(이력서, 컬처핏, 면접)와
    최종 추천 직무 목록을 DB에서 조회하여 반환합니다.
    
    이 API는 분석이 완료된 후 최종 유저 리포트 화면에서 호출됩니다.
    """,
    tags=["분석화면"]
)
def get_final_analysis_and_match_results(session_id: int,req: MatchRequest, db: Session = Depends(get_db)):
    
    query = db.query(InterviewRecord.analysis).filter(
        InterviewRecord.session_id == session_id
    )
    total_scores = defaultdict(float)
    category_counts = defaultdict(int) # 평균 계샨용
    analysis_list = [row.analysis for row in query.all()]
    for analysis_str in analysis_list:
        if not analysis_str:
            continue
        try:
            analysis_dict = json.loads(analysis_str)
        except json.JSONDecodeError:
            print(f"Warning: JSON 파싱 오류 발생. (데이터: {analysis_str})")
            continue
        for category_name, category_data in analysis_dict.items():
            
            if isinstance(category_data.get('score'), (int, float)):
                total_scores[category_name] += category_data['score']
                category_counts[category_name] += 1
            else:
                print(f"Warning: 'score' 누락 (category: {category_name})")
    
    average_scores = {}
    for category_name in total_scores:
        if category_counts[category_name] > 0:
            average_scores[category_name] = total_scores[category_name] / category_counts[category_name]
    
    print(dict(average_scores))
    matching_result = match(req,db)
    if matching_result==404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No embeddings found for the given user_id."
        )
    return {
        "final_score": average_scores,
        "match_response": matching_result
    }