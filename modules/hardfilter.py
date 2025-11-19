import dspy
from sqlalchemy import select
from sqlalchemy.orm import Session

from signatures.hardfilter import hardFilterSignature
from models.schemas import SkillFitResult, MatchResponse, UserProfile
from models.database import CompanyEmbedding, UserEmbedding
from database import get_db

class HardFilter:
    extractor = dspy.Predict(hardFilterSignature)

    def __init__(self, user_list: list[tuple[int, float]], requirements: str, db: Session):
        self.user_list = user_list
        self.requirements = requirements
        self.db = db
        
    def check(self,user_id: int) -> tuple[bool, str]:
        user_profile = self.db.query(UserEmbedding) \
            .filter(UserEmbedding.user_id == user_id) \
            .with_entities(UserEmbedding.education,
                           UserEmbedding.experiences,
                           UserEmbedding.certifications) \
            .first()

        if self.requirements == "" or self.requirements is None:
            return True, "자격조건 없음"
        
        response = HardFilter.extractor(
            requirements=requirements,
            education=user_profile.education,
            experiences=user_profile.experiences,
            certifications=user_profile.certifications
        )
        return response.is_match, response.reason
    
    def run(self):
        results = []
        for user in self.user_list:
            is_match, reason = self.check(user[0])
            print("reason:", reason)
            if is_match:
                results.append({
                    'user_id': user[0],
                    'score': user[1],
                    'reason': reason
                })
        return results

