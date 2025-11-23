from fastapi import APIRouter, Depends
import mlflow
from sqlalchemy.orm import Session
import pandas as pd

from database import get_db
from models.schemas import *
from models.database import CompanyEmbedding, CompanyCulturefitEmbedding
from modules.search import SoftMatch
from modules.embedding import Embedding
from modules.extract import InterviewExtractionModule
from modules.hardfilter import HardFilter

router = APIRouter(
    prefix="/company",
    tags=["기업용 API"],
)

@router.post("/hybrid_match",
    response_model=HybridMatchResponse,
    summary="하이브리드 매칭 테스트",
    description="""
    특정 채용공고에 대해 하이브리드 매칭 알고리즘을 실행하고,
    최종 후보자 ID와 점수, 하드 필터링 근거를 반환합니다.
    """,)
def test_hybrid_match(req: HybridMatchRequest, db: Session = Depends(get_db)):
    final_results = {}
    if mlflow.active_run():
        mlflow.end_run()
    with mlflow.start_run(run_name=f"Match_{req.jd_id}_{pd.Timestamp.now().strftime('%Y%m%d%H%M')}") as run:
        keyword_weight = 4
        mlflow.log_param("jd_id", req.jd_id)
        mlflow.log_param("keyword_weight_ratio", f"{keyword_weight}:1")
        mlflow.log_param("rrf_k_value", 60)
        mlflow.log_param("skill_weight: ", 0.7)
        mlflow.log_param("culture_weight: ", 0.3)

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

        softmatch_scores = SM.calculate_final_ranking(
            skillfit_scores,
            culturefit_scores
        )

        HF = HardFilter(softmatch_scores, req.requirements, db)
        final_scores = HF.run()
        
        final_results = []
        for candidate in final_scores: 
            user_data = {
                "user_id": candidate["user_id"],
                "skill_score": skillfit_scores.get(candidate["user_id"], 0),   # RRF 점수 가져오기
                "culture_score": culturefit_scores.get(candidate["user_id"], 0),   # 컬처핏 점수 가져오기
                "final_score": candidate["score"],                       # 최종 점수
                "reason": candidate["reason"]
            }
            final_results.append(user_data)
        
        # 💡 RRF 입력 데이터 (가장 초기 원점수) 기록
        mlflow.log_dict(keyword_results, "raw_data/0_keyword_raw_scores.json")
        mlflow.log_dict(vector_results, "raw_data/0_vector_raw_scores.json")
        
        # RRF 융합 후 점수 기록
        mlflow.log_dict(skillfit_scores, "raw_data/1_skillfit_rrf_normalized_scores.json")
        
        # 최종 컬처핏 점수 기록
        mlflow.log_dict(culturefit_scores, "raw_data/2_culturefit_raw_scores.json")
        
        # 최종 정렬 결과 기록
        mlflow.log_dict(dict(softmatch_scores), "raw_data/3_final_softmatch_ranking.json")
    
    mlflow.log_metric("HardFilter_Candidates_Count", len(final_scores))
    return final_results

# 기업 컬처핏 임베딩
@router.post("/extract_culturefit",
    response_model=ExtractCultureResponse,
    summary="기업 회원가입 기반 컬처핏 임베딩 생성 및 저장",
    description="""
    특정 기업의 기업 설명을 받아 컬처핏 임베딩을 생성합니다.
    \n- Schwartz 가치관 기반으로 임베딩을 생성합니다.
    \n- 생성된 임베딩 벡터를 DB에 저장합니다.
    \n- 기업 ID, 결합된 텍스트, 임베딩 벡터를 반환합니다.
    """,
)
def extract_culturefit(req: ExtractCultureRequest, db: Session = Depends(get_db)):  
    result = InterviewExtractionModule.culture(question=req.question, answer=req.answer)

    embedding = Embedding.schwartz_embedding(result)
    db_embedding = CompanyCulturefitEmbedding(
        company_id=req.company_id,
        company_name=req.company_name,
        original_text=f"Q: {req.question}\nA: {req.answer}",
        embedding=embedding
    )
    db.add(db_embedding)
    db.commit()
    db.refresh(db_embedding)
    return {
        "company_id": req.company_id,
        "original_text": db_embedding.original_text,
        "embedding": embedding
    }

@router.post("/insert_JD_Embedding",
    response_model= dict,
    summary="채용 공고 임베딩 생성 및 저장",
    description="""
    특정 채용 공고의 세부 직무, 직무 설명, 우대 사항을 결합하여 임베딩을 생성합니다.
    \n- 생성된 임베딩 벡터를 DB에 저장합니다.
    \n- 기업 ID, 채용 공고 ID를 반환합니다.
    """,
)
def insert_JD_Embedding(req:JDEmbeddingCreate, db: Session = Depends(get_db)):
    combined_text = f"{req.job_details}\n{req.job_description}\n{req.jd_preferred}"
    embedding = Embedding.model.encode(combined_text, convert_to_numpy=True)
    db_embedding = CompanyEmbedding(
        company_id=req.company_id,
        company_name=req.company_name,
        jd_id=req.jd_id,
        title=req.title,
        original_text=combined_text,
        embedding=embedding.tolist(),
        requirements=req.requirements
    )

    db.add(db_embedding)
    db.commit()
    return {
        "company_id": req.company_id,
        "jd_id": req.jd_id,
    }