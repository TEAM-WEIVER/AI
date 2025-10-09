import dspy
import json

from models.extract import ExtractionResult, ExtractionCultureResult
from signatures.softmatch import extractSignature

class ResumeExtractionModule(dspy.Module):
    extractor = dspy.Predict(extractSignature)

    @staticmethod
    def forward(essay: str) -> ExtractionResult:
        response = ResumeExtractionModule.extractor(essay=essay)
        return response.result

class InterviewExtractionModule(dspy.Module):
    extractor = dspy.ChainOfThought(extractSignature)

    @staticmethod
    def forward(quesiton:str, answer:str) -> ExtractionCultureResult:
        response = InterviewExtractionModule.extractor(quesiton=quesiton, answer=answer)
        return response.result