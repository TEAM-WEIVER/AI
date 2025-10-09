from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel

from models.extract import ExtractionResult
from models.evaluation import EvalRequest, EvalResponse, CategoryResult
from models.schemas import UserEmbeddingCreate, CompanyEmbeddingCreate
from models.database import UserEmbedding, CompanyEmbedding
from modules.extract import ResumeExtractionModule
from modules.evaluation import EvalModule
from modules.embedding import Embedding
from modules.search import SearchVector
from services.softmatch import make_RV
from database import get_db
router = APIRouter()

@router.post("/extract", response_model=ExtractionResult)
def extract_resume(resume_request: str = Body(..., embed=True)):
    result = ResumeExtractionModule.forward(resume_request)
    return result

@router.post("/evaluate")
async def evaluate(req: EvalRequest, response_model=EvalResponse):
    result = EvalModule.forward(question=req.question, answer=req.answer)
    return result

@router.post("/testEval")
async def testEVal(answer: str = Body(..., embed=True)):
    result = EvalModule.testTechnical(answer=answer)
    print(result)
    return result

data_example = {
    "experiences": [
        {
            "company": "카카오",
            "duration": "3년",
            "role": "백엔드 개발자"
        }
    ],
    "technical_skills": [
        "Java",
        "Spring",
        "Docker",
        "Kubernetes"
    ],
    "certifications": [
        "정보처리기사",
        "AWS 자격증"
    ]
}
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
    return db_embedding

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
    return db_embedding

@router.get("/softmatch/test")
def test_softmatch(user_id: int, db: Session = Depends(get_db)):
    RV = make_RV(db, user_id)
    if RV is None:
        return {"message": "No embeddings found for the given user_id."}
    results = SearchVector.skill_fit(RV, db)
    print(results[0].title, results[0].similarity)
    return results