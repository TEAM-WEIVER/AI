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
    def testTechnical(answer: str) -> Dict[Literal[1,2,3,4], str]:
        evaluator = dspy.Predict(TechnicalEvalSignature)
        response = evaluator(answer=answer)

        mlflow.set_experiment("interview_eval_baseline")
        run_name = f"testUser123_TechnicalEval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        with mlflow.start_run(run_name=run_name):
            mlflow.log_params({"user_id": "testUser123", "category": "technical"})
            mlflow.log_params({"original": answer})
            mlflow.log_param("rationale", response.rationale)

            mlflow.log_metric("score", response.technical)

        return response