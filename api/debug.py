from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func, select, desc
from pydantic import BaseModel
from langchain_text_splitters import RecursiveCharacterTextSplitter

from database import get_db
from models.extract import ExtractionResult
from models.evaluation import EvalRequest, EvalResponse
from models.schemas import *
from models.debug_sehemas import *
from models.database import UserEmbedding, CompanyEmbedding, UserCulturefitEmbedding, UserSkillKeyword
from modules.extract import ResumeExtractionModule, InterviewExtractionModule, SkillKeywordExtractionModule
from modules.evaluation import EvalModule
from modules.embedding import Embedding
from modules.interview import Interview
from modules.normalize import normalize
from dependency import get_eval_service, get_notification_service
from services.softmatch import *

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

@router.post("/debug/match",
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

@router.post("/debug/insert_user_skill_keyword")
def insert_user_skill_keyword(req:UserSkillKeywordRequest, db: Session = Depends(get_db)):
    keywords = SkillKeywordExtractionModule.forward(question=req.question, answer=req.answer)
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
    return canonical_tags, searchable_index_tags

@router.post("/debug/insert_user_skillfit_embedding")
def insert_user_skillfit_embedding(req: UserSkillfitEmbeddingCreate, db: Session = Depends(get_db)):
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    master_text = f"{req.resume_exp}\n\n{req.essays}\n\n{req.interview}"
    chunks = splitter.split_text(master_text)
    chunk_vectors = Embedding.model.encode(chunks)
    representative_vector = np.mean(chunk_vectors, axis=0)
    db_embedding = UserEmbedding(
        user_id=req.user_id,
        user_name=req.user_name,
        original_text=master_text,
        embedding=representative_vector.tolist(),
    )
    db.add(db_embedding)
    db.commit()
    return{
        "user_id": req.user_id,
        "num_chunks": len(chunks)
    }


@router.post("/debug/insert_JD_Embedding")
def insert_JD_Embedding(req:HybridMatchRequest, db: Session = Depends(get_db)):
    
    combined_text = f"{req.job_details}\n{req.job_description}\n{req.jd_preferred}"
    embedding = Embedding.model.encode(combined_text, convert_to_numpy=True)
    db_embedding = CompanyEmbedding(
        company_id=req.company_id,
        company_name=req.company_name,
        jd_id=req.jd_id,
        title=req.title,
        original_text=combined_text,
        embedding=embedding.tolist()
    )

    db.add(db_embedding)
    db.commit()
    return {
        "company_id": req.company_id,
        "jd_id": req.jd_id,
        "combined_text": combined_text
    }

# 기업에서 사용
@router.post("/debug/hybrid_match")
def test_hybrid_match(req: HybridMatchRequest, db: Session = Depends(get_db)):
    
    RV = db.query(CompanyEmbedding).filter(CompanyEmbedding.jd_id == req.jd_id).first()
    SM = SoftMatch(company_id=req.company_id, RV=RV, jd_skills=req.jd_skills, db=db)

    keyword_results = SM.keyword_skill_fit()
    vector_results = SM.vector_skill_fit()

    RRF_results = SM.reciprocal_rank_fusion([
        keyword_results, keyword_results, keyword_results, keyword_results,
        vector_results
        ])

    skillfit_top_ids = [user_id for user_id, score in RRF_results]
    skillfit_scores = dict(RRF_results)
    
    culturefit_scores = SM.vector_culture_fit(skillfit_top_ids)

    final_scores = SM.calculate_final_ranking(
        skillfit_scores,
        culturefit_scores
    )
    
    return final_scores