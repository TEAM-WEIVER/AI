import dspy
from sqlalchemy import select
from sqlalchemy.orm import Session

from signatures.hardfilter import hardFilterSignature
from models.schemas import SkillFitResult, MatchResponse
from models.database import CompanyEmbedding
from database import get_db

class HardFilter:
    extractor = dspy.Predict(hardFilterSignature)

    def __init__(self, company_list, education, experiences, certifications, db: Session):
        self.company_list = company_list
        self.education = education
        self.experiences = experiences
        self.certifications = certifications
        self.db = db
        
    def check(self,jd_id: int) -> tuple[bool, str]:

        JD=""
        if JD == "":
            return True, "자격조건 없음"
        
        response = HardFilter.extractor(
            JD=JD,
            education=self.education,
            experiences=self.experiences,
            certifications=self.certifications
        )
        return response.is_match, response.reason
    
    def run(self) -> MatchResponse:
        results = []
        for company in self.company_list:
            is_match, reason = self.check(company)
            print("reason:", reason)
            if is_match:
                results.append({
                    'company_id': company.company_id,
                    'company_name': company.company_name,
                    'jd_id': company.jd_id,
                    'title': company.title,
                    'similarity': company.similarity,
                    'reason': reason
                })
        return results

