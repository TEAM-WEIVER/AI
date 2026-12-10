from sqlalchemy import select, func, desc
from sqlalchemy.orm import Session
import numpy as np

from models.database import UserEmbedding, UserCulturefitEmbedding, CompanyCulturefitEmbedding, UserSkillKeyword
from models.debug_sehemas import DebugSkillFitResult
from modules.normalize import normalize

# 코사인 유사도 계산
class SoftMatch:
    skill_weight = 0.7
    culture_weight = 0.3
    k = 60 # 순위 하락의 민감도를 조절

    def __init__(self,company_id:int, RV: np.ndarray, jd_skills: list[str], db: Session):
        self.company_id = company_id
        self.RV = RV
        self.db = db
        self.jd_skills = jd_skills
    
    # 키워드 매칭 기반 스킬 적합도 계산
    def keyword_skill_fit(self) -> dict[int, int]:
        if not self.jd_skills:
            return {}
        
        canonical_tags, searchable_index_tags = normalize.IT_skills(self.jd_skills)

        # '일치하는 스킬 태그의 개수'를 계산하는 집계 함수
        match_count = func.count(UserSkillKeyword.skill_tag).label("match_count")

        stmt = (
            select(UserSkillKeyword.user_id, match_count)
            # 소문자로 비교: 예전 정규화가 남긴 표기(Javascript, Postgresql)도 맞춘다.
            .filter(func.lower(UserSkillKeyword.skill_tag).in_(list({tag.lower() for tag in searchable_index_tags})))
            .group_by(UserSkillKeyword.user_id)
            .order_by(desc(match_count)) # '일치 개수'가 많은 순서로 정렬
            .limit(100)
        )

        # 쿼리 실행 및 결과 반환
        keyword_results = {}

        # stmt를 실행하면 (user_id, match_count) 튜플의 리스트가 반환됨
        results = self.db.execute(stmt).fetchall()
        
        # RRF 융합을 위해 {user_id: score} 딕셔너리로 변환
        keyword_results = {
            user_id: int(count) for user_id, count in results
        }
        return keyword_results

    # 벡터 기반 스킬 적합도 계산
    def vector_skill_fit(self) -> list[DebugSkillFitResult]:
        query_vector = self.RV.embedding
        stmt = (
            select(
                UserEmbedding.user_id,
                (UserEmbedding.embedding.cosine_distance(query_vector)).label("distance")
            )
            .order_by("distance")
            .limit(100)
        )

        rows = self.db.execute(stmt).all()
        results_dict = {}

        for r in rows:
            user_id = r.user_id
            similarity_score = 1.0 - float(r.distance)
            results_dict[user_id] = similarity_score
            
        return results_dict
    
    # 벡터 기반 컬처 적합도 계산
    def vector_culture_fit(self, user_ids: list[int]):
        stmt = (
            select(CompanyCulturefitEmbedding.embedding)
            .filter(CompanyCulturefitEmbedding.company_id == self.company_id)
        )
        
        col = self.db.execute(stmt).scalar_one_or_none()
        if col is None:
            return None
        vector = np.array(col, dtype=np.float32).tolist()

        results_dict = {}
        
        # 유클리드 계산
        smtm2 = (
            select(
                UserCulturefitEmbedding.user_id,
                (UserCulturefitEmbedding.embedding.l2_distance(vector)).label("distance")
            )
            .filter(UserCulturefitEmbedding.user_id.in_(user_ids))
        )
        rows = self.db.execute(smtm2).all()

        for r in rows:
            results_dict[r.user_id] = 1 / (1 + r.distance)
            
        return results_dict
    
    # 최종 랭킹 계산
    def calculate_final_ranking(
        self,
        skillfit_scores: dict[int, float],
        culturefit_scores: dict[int, float] | None
    ) -> list[tuple[int, float]]:

        culturefit_scores = culturefit_scores or {}
        final_scores = {}
        
        for user_id in skillfit_scores.keys():
            # 스킬핏 점수
            skillfit_score = skillfit_scores.get(user_id, 0)
            # 컬처핏 점수
            culturefit_score = culturefit_scores.get(user_id, 0)
            # 가중 평균
            final_score = (skillfit_score * self.skill_weight) + (culturefit_score * self.culture_weight)
            final_scores[user_id] = final_score

        # 최종 점수 기준으로 내림차순 정렬
        final_sorted_ranking = sorted(
            final_scores.items(),
            key=lambda item: item[1],
            reverse=True
        )
        return final_sorted_ranking
    
    # RRF (Reciprocal Rank Fusion) 융합
    def reciprocal_rank_fusion(
        self,
        results_lists: list[dict[int, float]]
    ) -> list[tuple[int, float]]:
        
        # --- 1. 모든 user_id 수집 ---
        all_users = set()
        for score_dict in results_lists:
            all_users.update(score_dict.keys())

        if not all_users:
            return [] # 입력이 비어있으면 빈 리스트 반환

        # --- 2. 스코어를 순위(rank)로 변환 ---
        rank_dicts = []
        for score_dict in results_lists:
            sorted_users = sorted(score_dict.keys(), key=lambda uid: score_dict[uid], reverse=True)
            rank_dict = {user_id: rank + 1 for rank, user_id in enumerate(sorted_users)}
            rank_dicts.append(rank_dict)

        # --- 3. RRF 원점수(raw score) 계산 ---
        fused_scores = {} # {user_id: raw_rrf_score}
        for user_id in all_users:
            total_score = 0.0
            for rank_dict in rank_dicts:
                rank = rank_dict.get(user_id, self.k + len(all_users) * 2) 
                total_score += 1.0 / (self.k + rank)
            fused_scores[user_id] = total_score

        # --- 4. RRF 점수 정규화 (Min-Max Normalization) ---
        scores_list = fused_scores.values()
        max_score = max(scores_list)
        min_score = min(scores_list)
        score_range = max_score - min_score

        normalized_scores = {} # {user_id: normalized_score}
        
        if score_range == 0:
            # 모든 점수가 동일한 경우, 모두 1.0
            normalized_scores = {user_id: 1.0 for user_id in fused_scores.keys()}
        else:
            # 0-1 스케일로 Min-Max 정규화
            for user_id, score in fused_scores.items():
                normalized_scores[user_id] = (score - min_score) / score_range

        # --- 5. 최종 정렬 및 반환 ---
        final_ranked_tuples = sorted(
            normalized_scores.items(),
            key=lambda item: item[1], # item[1] == normalized_score
            reverse=True
        )
        
        return final_ranked_tuples
