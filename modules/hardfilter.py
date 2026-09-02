import dspy
from sqlalchemy.orm import Session

from signatures.hardfilter import hardFilterSignature
from models.database import ApplicantProfile
from models.hardfilter import HardFilteringResult
from modules.llm import use_fast_lm

class HardFilter:
    extractor = dspy.Predict(hardFilterSignature)

    def __init__(self, user_list: list[tuple[int, float]], requirements: str, db: Session):
        self.user_list = user_list
        self.requirements = requirements
        self.db = db
        
    def check(self,user_id: int) -> tuple[bool, str]:
        if self.requirements == "" or self.requirements is None:
            return True, "자격조건 없음"

        user_profile = self.db.query(ApplicantProfile) \
            .filter(ApplicantProfile.applicant_id == user_id) \
            .first()

        if user_profile is None:
            return False, "지원자 프로필 없음"
        
        with use_fast_lm():
            response = HardFilter.extractor(
                requirements=self.requirements,
                education=self._education_text(user_profile.educations),
                experiences=self._experience_text(user_profile.experiences),
                certifications=", ".join(user_profile.certifications or [])
            )
        return response.is_match, response.reason
    
    def run(self) -> list[HardFilteringResult]:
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

    @staticmethod
    def _education_text(educations: list[dict] | None) -> str:
        return "\n".join(
            " ".join(
                str(value)
                for value in [
                    item.get("text"),
                    item.get("education_level"),
                    item.get("school_name"),
                    item.get("major"),
                    item.get("graduation_status"),
                ]
                if value
            )
            for item in (educations or [])
        )

    @staticmethod
    def _experience_text(experiences: list[dict] | None) -> str:
        return "\n".join(
            " ".join(
                str(value)
                for value in [
                    item.get("text"),
                    item.get("experience_name"),
                    item.get("position_title"),
                    item.get("employment_type"),
                    item.get("start_date"),
                    item.get("end_date"),
                    item.get("responsibilities"),
                ]
                if value
            )
            for item in (experiences or [])
        )
