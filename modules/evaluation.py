from typing import Optional, Dict, Any, Literal
from pydantic import BaseModel
import os
import re
import json
import dspy
import mlflow
from datetime import datetime

from signatures.evaluation import ConsistencyEvalSignature, TechnicalEvalSignature
from models.evaluation import EvalRequest, EvalResponse, CategoryResult

class EvalModule:

    @staticmethod
    def forward(question: str, answer: str) -> Dict[str, Any]:
        evaluator = dspy.ChainOfThought(ConsistencyEvalSignature)

        response = EvalModule.evaluator(question=question, answer=answer)
        parsed = EvalResponse(
            scores={
                k: CategoryResult(score=response.scores[k], rationale=response.rationales[k])
                for k in response.scores.keys()
            },
            overall_comment=response.overall_comment,
        )
        return parsed
    
    @staticmethod
    def testTechnical(role:str, question:str, skill:str, answer: str) -> float:
        evaluator = dspy.Predict(TechnicalEvalSignature)
        response = evaluator(role=role,skill=skill,question=question,answer=answer)
        scores = [
            getattr(response.technical, field).score
            for field in response.technical.model_fields
        ]
        rationales = [
            getattr(response.technical, field).rationale
            for field in response.technical.model_fields
        ]

        final_score = sum(scores) / len(scores)

        mlflow.set_experiment("interview_eval_baseline")
        run_name = f"testUser123_TechnicalEval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        with mlflow.start_run(run_name=run_name):
            mlflow.log_params({"user_id": "testUser123", "category": "technical"})
            mlflow.log_params({"original": answer})
            mlflow.log_param("rationales", " | ".join(rationales))

            mlflow.log_metric("score", final_score)

        return final_score