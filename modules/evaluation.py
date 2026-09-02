from typing import Dict
import dspy
import asyncio
from tenacity import retry, stop_after_attempt, wait_exponential

from signatures.evaluation import *
from models.evaluation import EvaluationResult, CriterionSummary, FinalReport
from models.debug_sehemas import InterviewData
from modules.llm import use_reasoning_lm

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
    
    async def forward_all(self, question: str, answer: str) -> Dict[str, EvaluationResult]:
        loop = asyncio.get_running_loop()
        results = {}

        # 각 기준별 평가를 별도 스레드 작업으로 생성
        tasks = []
        for criterion in self.ALL_CRITERIA: # 현재는 모든 기준으로 평가 진행
            tasks.append(
                loop.run_in_executor(
                    None, 
                    self.dynamic_evaluator.forward_single_criterion, 
                    criterion, question, answer
                )
            )
        
        # 모든 기준 평가 병렬 대기
        eval_outputs = await asyncio.gather(*tasks)

        for criterion, result in zip(self.ALL_CRITERIA, eval_outputs):
            results[criterion] = result
            
        return results

    async def run(self, interview_json: InterviewData) -> CriterionSummary:
        # 1. 모든 Turn에 대한 평가 Task 생성
        turn_tasks = []
        for turn in interview_json.turns:
            turn_tasks.append(self.forward_all(turn.question, turn.answer))
        
        # 2. 전체 Turn 병렬 실행
        all_turn_results = await asyncio.gather(*turn_tasks, return_exceptions=True) # return_exceptions=True로 설정하여 일부 Turn 실패가 전체를 망치지 않게 함
        
        # 3. Aggregation Logic
        aggregation_data = {
            criterion: {"scores": [], "rationales": [], "reasonings": [], "evidence_quotes": []} 
            for criterion in self.ALL_CRITERIA
        }

        for turn_result in all_turn_results:
            if isinstance(turn_result, Exception):
                continue
            
            criterion: str
            res: EvaluationResult

            for criterion, res in turn_result.items():
                if res.score is not None:
                    aggregation_data[criterion]["scores"].append(res.score)
                aggregation_data[criterion]["rationales"].append(res.rationale)
                aggregation_data[criterion]["reasonings"].append(res.reasoning)
                aggregation_data[criterion]["evidence_quotes"].append(res.evidence_quote)
        
        # 4. Final Report Generation
        summary_dict = {}
        all_criteria_averages = []

        for criterion, data in aggregation_data.items():
            scores = data["scores"]
            
            avg_score = None
            if scores:
                avg_score = sum(scores) / len(scores)
                all_criteria_averages.append(avg_score)
            
            summary_dict[criterion] = CriterionSummary(
                average_score=avg_score,
                scores_per_turn=scores,
                rationales=data["rationales"],
                reasonings=data["reasonings"],
                evidence_quotes=data["evidence_quotes"]
            )            

        overall = sum(all_criteria_averages) / len(all_criteria_averages) if all_criteria_averages else 0.0

        return FinalReport(
            criteria_summary=summary_dict,
            overall_score=overall
        )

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
    
    # 개별 평가에 대한 재시도 로직
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _safe_execute(self, module: dspy.Module, question: str, answer: str):
        with use_reasoning_lm():
            return module(question=question, answer=answer)

    def forward_single_criterion(self, criterion: str, question: str, answer: str) -> EvaluationResult:
        """단일 기준에 대한 평가 수행 및 에러 격리"""
        module = self.eval_modules.get(criterion)
        
        if not module:
            return EvaluationResult(score=None, rationale=f"Evaluator '{criterion}' missing.")

        try:
            # dspy 호출 (Sync call)
            response = self._safe_execute(module, question, answer)
            
            return EvaluationResult(
                score=getattr(response, "score", None),
                rationale=getattr(response, "rationale", ""),
                reasoning=getattr(response, "reasoning", None),
                evidence_quote=getattr(response, "evidence_quote", None)
            )
        
        except Exception as e:
            # Fail-safe 반환값
            return EvaluationResult(score=None, rationale=f"Evaluation Failed: {str(e)}")
