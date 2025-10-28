from fastapi import APIRouter, Body, Depends, BackgroundTasks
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

@router.post(
    "/extract_resume",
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

@router.post("/extract_interview/culturefit")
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
        "extracted_culturefit": result
    }

@router.post("/testEval")
async def testEVal(req: TestTechEvalRequest, db: Session = Depends(get_db), eval_service: EvalModule = Depends(get_eval_service)):
    # 1. 기술 평가
    result = await eval_service.testTechnical(role=req.role, question=req.question, answer=req.answer)

    if(result["technical"].score >= 2):
        embedding = Embedding.user_tech_embedding(result["skill_stack"])
        insert_technical(db, req.user_id, req.user_name, embedding, result["skill_stack"])

    return result["technical"]

@router.post("/insert_embedding")
def insert_embedding(data: UserEmbeddingCreate, db: Session = Depends(get_db)):
    
    embeddings, categories, texts = Embedding.resume_embedding(data.original_data)
    embeddings_list = []
    for emb, cat, text in zip(embeddings, categories, texts):
        db_embedding = UserEmbedding(
            user_id=data.user_id,
            user_name=data.user_name,
            original_text=text,
            embedding=emb.tolist(),
            category=cat
        )
        embeddings_list.append(db_embedding)

    db.add_all(embeddings_list)
    db.commit()
    db.refresh(db_embedding)
    return {
        "user_id": data.user_id,
        "num_embeddings": len(embeddings_list)
    }

@router.post("/insert_company_embedding")
def insert_company_embedding(data: CompanyEmbeddingCreate, db: Session = Depends(get_db)):
    
    embedding = Embedding.JD_embedding(data.job_description,data.requirements,data.preferential_treatment)
    original_text = f"직업 설명:{data.job_description}, 자격요건:{data.requirements}, 우대사항:{data.preferential_treatment}"
    
    db_embedding = CompanyEmbedding(
        company_id=data.company_id,
        company_name=data.company_name,
        jd_id=data.jd_id,
        title=data.title,
        original_text=original_text,
        embedding=embedding.tolist()
    )

    db.add(db_embedding)
    db.commit()
    db.refresh(db_embedding)
    return {
        "company_id": data.company_id,
        "jd_id": data.jd_id
    }

@router.post("/match/test")
def test_match(req:MatchRequest, db: Session = Depends(get_db)):
    RV = make_RV(db, req.user_id)
    if RV is None:
        return {"message": "No embeddings found for the given user_id."}
    SM = SoftMatch(user_id=req.user_id, RV=RV, db=db)
    results = SM.run()
    HF = HardFilter(results, req.education, req.experiences, req.certifications, db)
    final_results = HF.run()
    return final_results

@router.post("/interview", response_model=InterviewResponse)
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