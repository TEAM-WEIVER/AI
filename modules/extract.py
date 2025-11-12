import dspy
import json

from models.extract import ExtractionResult, ExtractionCultureResult
from signatures.softmatch import extractSignature, extractCultureSignature, extractSkillSignature, extractSkillKeywordSignature

class ResumeExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSignature)

    @staticmethod
    def forward(essay: str) -> ExtractionResult:
        response = ResumeExtractionModule.extractor(essay=essay)
        return response.result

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

class SkillKeywordExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSkillKeywordSignature)

    @staticmethod
    def forward(question: str, answer: str) -> list[str]:
        response = SkillKeywordExtractionModule.extractor(question=question, answer=answer)
        return response.skill