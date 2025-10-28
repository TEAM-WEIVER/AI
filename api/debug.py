from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db
from models.schemas import *
from modules.evaluation import EvalModule
from dependency import get_eval_service, get_notification_service

router = APIRouter(
    tags=["DEBUG"]
)

@router.post("/debug/testEval")
async def testEVal(req: TestTechEvalRequest, db: Session = Depends(get_db), eval_service: EvalModule = Depends(get_eval_service)):
    # 1. 기술 평가
    result = await eval_service.testTechnical(role=req.role, question=req.question, answer=req.answer)

    if(result["technical"].score >= 2):
        embedding = Embedding.user_tech_embedding(result["skill_stack"])
        insert_technical(db, req.user_id, req.user_name, embedding, result["skill_stack"])

    return result["technical"]

@router.post("/debug/insert_embedding")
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

@router.post("/debug/insert_company_embedding")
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