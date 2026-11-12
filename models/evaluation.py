from pydantic import BaseModel, Field, field_validator
from typing import Optional, Dict, Union, List, Literal
from enum import Enum

class EvalRequest(BaseModel):
    question: str
    answer: str
    
class CategoryResult(BaseModel):
    score: float
    rationale: str

class EvalResponse(BaseModel):
    scores: Dict[str, CategoryResult]
    overall_comment: str

SCORING_GUITDE = {
    "개념 이해도 (Concept)" : {
        "5 (Expert)": "핵심 원리뿐 아니라 내부 동작(구현·메커니즘)을 정확히 설명하고, 경계조건·예외 사례까지 언급함. 예: “GC 동작방식은 …, 이 경우 메모리 파편화가 발생할 수 있으므로 …",
        "4 (High)": "핵심 원리와 주요 개념을 명확히 설명. 일부 내부 동작·세부 이슈에 대한 언급이 있음. 예: “GIL은 … 때문에 존재하고, 멀티스레딩 성능에 영향을 줌.”",
        "3 (Medium)": "기본 개념을 정확히 설명할 수 있고 일반적 사용 맥락을 이해함. 내부 구현 세부사항은 다소 부족. 예: “GIL이 존재해서 CPU 바운드 작업엔 영향이 있음.”",
        "2 (Low)": "용어 정의는 할 수 있으나 개념의 핵심 연결(왜 그런지)이 약함. 설명이 표면적임. 예: “GIL이 뭔지는 아는데, 실무에서 어떤 문제가 생기는지는 잘 모름.”",
        "1 (Very Low)": "용어를 어설프게 사용하거나 혼동. 기본 개념 설명에서 오류가 존재함. 예: “GIL은 병렬 처리를 가능하게 하는 것” (오류)",
        "0 (None)": "개념에 대한 언급이 없거나, 전혀 다른 개념을 설명함."
    },
    "실무 적용력 (Practical Use)": {
      "5 (Expert)": "구체적 프로젝트 경험과 함께, 구성·설계·코드 수준의 적용 예시를 제시. 도구·라이브러리 선택 이유와 trade-off까지 설명. 예: “ETL 파이프라인에서 Spark를 선택한 이유는 … 구현은 이렇게 했다…”",
      "4 (High)": "실무에서 직접 적용한 사례를 명확히 설명. 선택 근거와 결과(성능/효율 개선 등)를 제시.",
      "3 (Medium)": "실무 적용 경험이 있으나 상세 구현·튜닝 부분이 약함. 일반적 절차·방법론은 알고 있음.",
      "2 (Low)": "이론적 적용 방식이나 작은 스크립트 수준의 경험만 존재. 대규모/복잡한 상황 적용 경험 부족.",
      "1 (Very Low)": "실무 경험이 거의 없거나, 경험이 있다 하더라도 역할이 모호(관찰자 수준).",
      "0 (None)": "실무 적용과 관련한 언급 없음."
    },
    "문제 해결력 (Problem Solving)": {
      "5 (Expert)": "복잡한 문제를 구조적으로 분해하여 해결한 사례(가설→검증→결과)를 구체적으로 제시. 대안 비교 및 실패 원인 분석 포함.",
      "4 (High)": "문제 발생 원인 진단 + 해결책 제시 + 일부 성과(정량적 개선)를 제시.",
      "3 (Medium)": "논리적 해결 접근법 제시 가능. 일부 단계(예: 원인 규명)가 모호할 수 있음.",
      "2 (Low)": "해결책이 표면적이거나 특정 상황에서만 통용되는 수준. 문제를 구조화하는 능력 부족.",
      "1 (Very Low)": "문제에 대한 인식은 있으나 해결 로직·구체적 방안이 없음.",
      "0 (None)": "문제 해결에 관한 언급 없음."
    },
    "확장성 & 최적화 (Scalability & Optimization)": {
      "5 (Expert)": "시스템 레벨의 병목 식별 및 근본적 해결(아키텍처 개선, 분산 설계, 비용-성능 트레이드오프) 제시. 벤치마크/측정 지표를 통한 근거 제시.",
      "4 (High)": "성능 병목 파악 및 구체적 최적화 기법(캐싱, 인덱싱, 파티셔닝 등) 적용 사례 제시. 일부 성과 수치 제시.",
      "3 (Medium)": "일반적인 최적화 기법을 알고 있으며 적용 방안을 설명하나, 대규모 상황에서의 구체적 수치·설계는 부족.",
      "2 (Low)": "단순한 튜닝(예: 파라미터 조정) 수준의 이해. 확장성/아키텍처 관점의 사고 부족.",
      "1 (Very Low)": "확장성 개념 이해가 불충분하거나 오해가 있음.",
      "0 (None)": "확장성/최적화에 대한 언급 없음."
    }
}

class Eval(BaseModel):
    score: float = Field(..., description="0~5 사이의 점수")
    rationale: str = Field(..., description="점수에 대한 근거")

class ITEvalResult(BaseModel):
    skill_stack: list[str] = Field(..., description="지원자의 답변에서 언급되거나 사용된 주요 기술 스택 리스트")

    concept: Eval = Field(..., description=SCORING_GUITDE["개념 이해도 (Concept)"])
    practical_use: Eval = Field(..., description=SCORING_GUITDE["실무 적용력 (Practical Use)"])
    problem_solving: Eval = Field(..., description=SCORING_GUITDE["문제 해결력 (Problem Solving)"])
    scalability_optimization: Eval = Field(..., description=SCORING_GUITDE["확장성 & 최적화 (Scalability & Optimization)"])

class CriteriaOptions(str, Enum):
    A = "consistency"
    B = "logic"
    C = "adaptability"
    D = "problem_solving"
    E = "collaboration"
    F = "learning"

class EvaluationTask(BaseModel):
    session_id: int
    question: str
    answer: str
    criteria: List[CriteriaOptions]
    role: str

CRITERIA = ("consistency", "logic", "adaptability", "problem_solving", "collaboration", "learning")


class EvaluationResult(BaseModel):
    score: Optional[float] = Field(default=None, ge=1, le=5, allow_inf_nan=False, strict=True)
    rationale: str
    reasoning: Optional[str] = None
    evidence_quote: Optional[str] = None
    status: Literal["success", "error"] = "success"
    error_type: Optional[str] = None

    @field_validator("rationale")
    @classmethod
    def require_rationale(cls, value):
        if not value.strip():
            raise ValueError("Evaluation rationale must not be blank.")
        return value


class TurnEvaluation(EvaluationResult):
    turn_id: int = Field(ge=1)
    sequence: int = Field(ge=1)
    question_code: Optional[str] = None


class EvaluationCoverage(BaseModel):
    expected: int = 0
    succeeded: int = 0
    failed: int = 0

class TurnScore(BaseModel):
    """단일 평가 턴에서 특정 기준에 대해 부여된 점수와 관련 메타데이터"""
    turn_id: Union[int, str] = Field(..., description="평가 턴의 고유 ID 또는 인덱스")
    score: float = Field(..., description="해당 턴에서 부여된 점수")

# 평가 기준 요약 정보의 모델
class CriterionSummary(BaseModel):
    """특정 평가 기준에 대한 종합 요약 정보"""
    average_score: Optional[float] = Field(..., description="해당 기준의 모든 턴 점수의 평균")
    scores_per_turn: List[Optional[float]] = Field(..., description="입력 턴 순서의 점수. 실패 항목은 null을 유지한다.")
    rationales: List[str] = Field(..., description="해당 기준에 대해 수집된 모든 근거(Rationale) 텍스트 모음")
    reasonings: List[Optional[str]] = Field(..., description="해당 기준에 대해 수집된 모든 생각 사슬(Reasoning) 텍스트 모음")
    evidence_quotes: List[Optional[str]] = Field(..., description="해당 기준을 뒷받침하기 위해 수집된 모든 인용(Evidence Quotes) 텍스트 모음")
    turn_results: List[TurnEvaluation] = Field(default_factory=list)

class FinalReport(BaseModel):
    criteria_summary: Dict[str, CriterionSummary]
    overall_score: Optional[float]
    status: Literal["complete", "partial", "failed"] = "complete"
    coverage: EvaluationCoverage = Field(default_factory=EvaluationCoverage)
    evaluation_version: Optional[str] = None
