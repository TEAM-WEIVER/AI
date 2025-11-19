import json
from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException, status
import mlflow
from sqlalchemy.orm import Session
from pydantic import BaseModel
from collections import defaultdict
import pandas as pd

from database import get_db
from models.schemas import *
from models.database import CompanyEmbedding
from modules.embedding import Embedding
from modules.search import SoftMatch
from modules.hardfilter import HardFilter

router = APIRouter(
    prefix="/company",
    tags=["기업용 API"],
)

@router.post("/hybrid_match",)
def test_hybrid_match(req: HybridMatchRequest, db: Session = Depends(get_db)):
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
    return final_scores
