import dspy

from models.extract import ExtractionResult, ExtractionCultureResult
from signatures.softmatch import extractSignature, extractCultureSignature, extractSkillSignature, extractSkillKeywordSignature

# 이력서 추출 모듈
class ResumeExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSignature)

    @staticmethod
    def forward(essay: str) -> ExtractionResult:
        response = ResumeExtractionModule.extractor(essay=essay)
        return response.result

# 인터뷰 추출 모듈
class InterviewExtractionModule(dspy.Module):
    @staticmethod
    def culture(question:str, answer:str) -> ExtractionCultureResult:
        extractor = dspy.ChainOfThought(extractCultureSignature)
        response = extractor(question=question, answer=answer)
        return response.completions[0]['values']
    
    @staticmethod
    def skill(question:str, answer:str) -> list[str]:
        extractor = dspy.Predict(extractSkillSignature)
        response = extractor(question=question, answer=answer)
        return response.skill

# 기술 키워드 추출 모듈
class SkillKeywordExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSkillKeywordSignature)

    @staticmethod
    def forward(question: str, answer: str) -> list[str]:
        response = SkillKeywordExtractionModule.extractor(question=question, answer=answer)
        return response.skill