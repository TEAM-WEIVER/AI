from sqlalchemy import select, text
from sqlalchemy.orm import Session
import numpy as np
from typing import Dict

from models.database import CompanyEmbedding, UserCulturefitEmbedding, CompanyCulturefitEmbedding
from models.schemas import SkillFitResult, CultureFitResult
from database import get_db

# 코사인 유사도 계산
class SoftMatch:
    top_k = 5
    weight_skill = 0.7
    weight_culture = 0.3

    def __init__(self, RV: np.ndarray, user_id: int, db: Session):
        self.RV = RV
        self.user_id = user_id
        self.db = db

    def run(self) -> list[SkillFitResult]:
        skill_results = self.skill_fit()
        culture_results = self.culture_fit()
        culture_dict: Dict[int, CultureFitResult] = {
            c.company_id: c for c in culture_results
        }
        combined_results = []
        for s in skill_results:
            c = culture_dict.get(s.company_id)
            if c:
                combined_similarity = (
                    SoftMatch.weight_skill * s.similarity + SoftMatch.weight_culture * c.similarity
                )
                combined_results.append(SkillFitResult(
                    company_id=s.company_id,
                    company_name=s.company_name,
                    jd_id=s.jd_id,
                    title=s.title,
                    similarity=combined_similarity))

        top_results = sorted(combined_results, key=lambda x: x.similarity, reverse=True)[:SoftMatch.top_k]
        print("Top Results:", top_results)
        return top_results    
    
    def skill_fit(self) -> list[SkillFitResult]:
        
        RV_list = self.RV.tolist()
        stmt = (
            select(
                CompanyEmbedding.company_id,
                CompanyEmbedding.company_name,
                CompanyEmbedding.jd_id,
                CompanyEmbedding.title,
                (CompanyEmbedding.embedding.cosine_distance(RV_list)).label("distance")
            )
            .order_by("distance")
            .limit(10)
        )

        rows = self.db.execute(stmt).all()
        results = []

        for r in rows:
            results.append(SkillFitResult(
                company_id=r.company_id,
                company_name=r.company_name,
                jd_id=r.jd_id,
                title=r.title,
                similarity=1 - r.distance
            ))
        return results

    def culture_fit(self) -> list[CultureFitResult]:
        # 유저 벡터 불러오기
        stmt = (
        select(UserCulturefitEmbedding.embedding)
        .where(UserCulturefitEmbedding.user_id == self.user_id)
        )
        col = self.db.execute(stmt).scalar_one_or_none()
        if col is None:
            return None
        vector = np.array(col, dtype=np.float32).tolist()

        # 코사인 유사도 계산
        smtm2 = (
            select(
                CompanyCulturefitEmbedding.company_id,
                CompanyCulturefitEmbedding.company_name,
                (CompanyCulturefitEmbedding.embedding.cosine_distance(vector)).label("distance")
            )
            .limit(10)
        )
        rows = self.db.execute(smtm2).all()

        sorted_rows = sorted(rows, key=lambda x: x[2]) 

        results = []

        for r in sorted_rows:
            results.append(CultureFitResult(
                company_id=r.company_id,
                company_name=r.company_name,
                similarity=1 - r.distance
            ))

        return results

