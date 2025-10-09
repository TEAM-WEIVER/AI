from sqlalchemy import select
from sqlalchemy.orm import Session
import numpy as np

from models.database import CompanyEmbedding
from models.schemas import skillFitResult

# 코사인 유사도 계산
class SearchVector:
    top_k = 5

    @staticmethod
    def skill_fit(RV: np.ndarray, db: Session) -> list[skillFitResult]:
        
        RV_list = RV.tolist()
        stmt = (
            select(
                CompanyEmbedding.company_id,
                CompanyEmbedding.company_name,
                CompanyEmbedding.jd_id,
                CompanyEmbedding.title,
                (CompanyEmbedding.embedding.cosine_distance(RV_list)).label("distance")
            )
            .order_by("distance")
            .limit(SearchVector.top_k)
        )

        rows = db.execute(stmt).all()
        results = []

        for r in rows:
            results.append(skillFitResult(
                company_id=r.company_id,
                company_name=r.company_name,
                jd_id=r.jd_id,
                title=r.title,
                similarity=1 - r.distance
            ))
        return results

    @staticmethod
    def culture_fit(RV: np.ndarray, vecort_db, db: Session):
        pass