import dspy

from models.extract import ExtractionResult, ExtractionCultureResult
from modules.llm import use_fast_lm
from signatures.softmatch import extractSignature, extractCultureSignature, extractSkillSignature, extractSkillKeywordSignature

# 이력서 추출 모듈
class ResumeExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSignature)

    @staticmethod
    def forward(essay: str) -> ExtractionResult:
        with use_fast_lm():
            response = ResumeExtractionModule.extractor(essay=essay)
        return response.result

# 인터뷰 추출 모듈
class InterviewExtractionModule(dspy.Module):
    @staticmethod
    def culture(question:str, answer:str) -> ExtractionCultureResult:
        extractor = dspy.ChainOfThought(extractCultureSignature)
        with use_fast_lm():
            response = extractor(question=question, answer=answer)
        return response.completions[0]['values']
    
    @staticmethod
    def skill(question:str, answer:str) -> list[str]:
        extractor = dspy.Predict(extractSkillSignature)
        with use_fast_lm():
            response = extractor(question=question, answer=answer)
        return response.skill

# 기술 키워드 추출 모듈
class SkillKeywordExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSkillKeywordSignature)

    @staticmethod
    def forward(question: str, answer: str) -> list[str]:
        with use_fast_lm():
            response = SkillKeywordExtractionModule.extractor(question=question, answer=answer)
        return response.skill
