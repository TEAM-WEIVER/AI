from typing import Optional, Dict, Any, Literal
from pydantic import BaseModel
import os
import re
import json
import dspy
import mlflow
from datetime import datetime
import asyncio

from signatures.evaluation import *
from models.evaluation import EvalRequest, EvalResponse, CategoryResult, EvaluationResult
from models.debug_sehemas import InterviewData

class EvalModule:
    ALL_CRITERIA = [
        "consistency", 
        "logic", 
        "adaptability", 
        "problem_solving", 
        "collaboration", 
        "learning"
    ]

    def __init__(self):
        self.dynamic_evaluator = DynamicEvalModule()

    async def forward(self, question: str, answer: str, criteria: list[str]) -> Dict[str, CategoryResult]:
        evaluation_output = await asyncio.to_thread(
            self.dynamic_evaluator.forward,
            question=question,
            answer=answer, 
            criteria=criteria
        )
        return evaluation_output

    async def forward_all(self, question: str, answer: str) -> Dict[str, EvaluationResult]:
        evaluation_output = await asyncio.to_thread(
            self.dynamic_evaluator.forward,
            question=question,
            answer=answer, 
            criteria=self.ALL_CRITERIA 
        )
        return evaluation_output
    
    async def run(self,interview_json: InterviewData):
        interview_history = []

        aggregation_data = {
            criterion: {"scores": [], "rationales": [], "reasonings": [], "evidence_quotes": []} 
            for criterion in self.ALL_CRITERIA
        }

        for turn in interview_json.turns:
            current_question = turn.question
            current_answer = turn.answer

            eval_results = await self.forward_all(
                question=current_question,
                answer=current_answer
            )

            turn_evaluation = {
                "question": current_question,
                "answer": current_answer,
                "evaluations": eval_results
            }
            interview_history.append(turn_evaluation)

            for criterion in self.ALL_CRITERIA:
                aggregation_data[criterion]["scores"].append(eval_results[criterion].score)
                aggregation_data[criterion]["rationales"].append(eval_results[criterion].rationale)
                aggregation_data[criterion]["reasonings"].append(eval_results[criterion].reasoning)
                aggregation_data[criterion]["evidence_quotes"].append(eval_results[criterion].evidence_quote)


        final_report = {
            "criteria_summary": {},
            "overall_score": None,
            "full_history": interview_history # 턴별 상세 평가 내역
        }
        
        all_criteria_averages = []

        for criterion, data in aggregation_data.items():
            scores = data["scores"]
            
            avg_score = None
            if scores:
                avg_score = sum(scores) / len(scores)
                all_criteria_averages.append(avg_score)
            
            # 5. "criteria_summary"에 기준별 요약 정보 추가
            #    (수정된 부분: reasoning, evidence_quote 리스트 추가)
            final_report["criteria_summary"][criterion] = {
                "average_score": avg_score,         
                "scores_per_turn": scores,          
                "rationales": data["rationales"],    # 해당 기준의 모든 근거 모음
                "reasonings": data["reasonings"],    # 해당 기준의 모든 생각 사슬 모음
                "evidence_quotes": data["evidence_quotes"] # 해당 기준의 모든 인용 모음
            }

        return final_report

    # async def testTechnical(self, role:str, question:str, answer: str) -> Dict:
    #     response = await asyncio.to_thread(
    #         self.tech_evaluator,
    #         role=role,
    #         question=question,
    #         answer=answer
    #     )
    #     eval_result = response.technical
    #     skill_stack = eval_result.skill_stack
    #     eval_field_names = [
    #         "concept", 
    #         "practical_use", 
    #         "problem_solving", 
    #         "scalability_optimization"
    #     ]
    #     scores = [getattr(eval_result, field).score for field in eval_field_names]
    #     rationales = [getattr(eval_result, field).rationale for field in eval_field_names]

    #     final_score = sum(scores) / len(scores) if scores else 0.0
    #     combined_rationale = " | ".join(rationales)

    #     mlflow.set_experiment("interview_eval_baseline")
    #     run_name = f"testUser123_TechnicalEval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    #     with mlflow.start_run(run_name=run_name):
    #         mlflow.log_params({"user_id": "testUser123", "category": "technical"})
    #         mlflow.log_params({"original": answer})
    #         mlflow.log_param("rationale", combined_rationale)

    #         mlflow.log_metric("score", final_score)

    #     return {
    #         "skill_stack": skill_stack,
    #         "technical": CategoryResult(score=final_score,rationale= combined_rationale)
    #     }

class DynamicEvalModule(dspy.Module):
    def __init__(self):
        super().__init__()
        
        self.eval_modules = {
            "consistency": dspy.ChainOfThought(ConsistencyEvalSignature),
            "logic": dspy.ChainOfThought(LogicEvalSignature),
            "adaptability": dspy.ChainOfThought(AdaptabilityEvalSignature),
            "problem_solving": dspy.ChainOfThought(ProblemSolvingEvalSignature),
            "collaboration": dspy.ChainOfThought(CollaborationEvalSignature),
            "learning": dspy.ChainOfThought(LearningEvalSignature)
        }

    def forward(self, question: str, answer: str, criteria: list[str]) -> Dict[str, EvaluationResult]:
        """
        요청된 criteria 리스트에 대해서만 동적으로 평가를 수행합니다.
        """
        
        # 결과를 저장할 딕셔너리
        results: Dict[str, EvaluationResult] = {}
        
        # 입력받은 criteria 리스트를 순회
        for criterion in criteria:
            
            # 1. 맵(dict)에서 해당 criterion 문자열에 매핑된 평가 모듈을 찾습니다.
            eval_module = self.eval_modules.get(criterion)
            
            if eval_module:
                # 2. 모듈이 존재하면 실행 (LLM 호출 발생)
                response = eval_module(question=question, answer=answer)
                
                # 3. EvaluationResult 객체로 결과를 저장
                results[criterion] = EvaluationResult(
                    score=response.score,
                    rationale=response.rationale,
                    reasoning=response.reasoning,
                    evidence_quote=getattr(response, "evidence_quote", None)
                )
            else:
                # 4. (예외 처리)
                print(f"Warning: No evaluator registered for criterion '{criterion}'. Skipping.")
                results[criterion] = EvaluationResult(
                    score=None,
                    rationale=f"Evaluator '{criterion}' not found."
                )
        return results