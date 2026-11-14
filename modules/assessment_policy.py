"""Server-owned interview stages. No provider, database or API dependencies."""
import re
from copy import deepcopy

PLAN_VERSION = "2026-11-11-evidence-v1"
ASSESSMENT_CRITERIA = (
    "consistency", "logic", "adaptability", "problem_solving", "collaboration", "learning",
    "technical_accuracy",
)

STAGES = {
    "experience_context": {
        "primary_criteria": ["problem_solving"],
        "objective": "경험의 문제·제약과 본인의 선택 조건을 확인한다.",
        "expected_evidence": ["문제와 제약", "본인의 선택과 판단 이유"],
    },
    "role_and_choice": {
        "primary_criteria": ["problem_solving"],
        "objective": "선택 프로젝트에서 본인 역할을 구분하고 맡은 범위의 선택 이유를 확인한다.",
        "expected_evidence": ["팀과 본인의 역할 구분", "본인 작업의 선택 조건과 이유"],
    },
    "principle_cs": {
        "primary_criteria": ["technical_accuracy"],
        "objective": "같은 기술 주제의 핵심 동작 원리와 관련 CS 개념을 설명하게 한다.",
        "expected_evidence": ["핵심 동작 과정", "관련 CS 개념과 인과관계"],
    },
    "boundary_transfer": {
        "primary_criteria": ["technical_accuracy", "problem_solving"],
        "objective": "같은 원리에 조건 하나를 바꾸어 실패·경계조건과 판단 재검토를 확인한다.",
        "expected_evidence": ["명시적으로 변경한 조건", "원리의 한계와 영향", "유지 또는 조정의 이유"],
    },
    "portfolio_context": {
        "primary_criteria": ["problem_solving"],
        "objective": "저장된 프로젝트 시작 질문으로 경험과 본인 역할의 문맥을 확인한다.",
        "expected_evidence": ["프로젝트와 본인 역할", "실제 질문 범위의 경험 설명"],
    },
}


def assessment_plan(code, *, portfolio=False, topic="", intent=""):
    match = re.fullmatch(r"S_(\d{2})_(\d{2})", code or "")
    if not match:
        return None
    number, followup = map(int, match.groups())
    if followup > (3 if portfolio else 2):
        return None
    if portfolio:
        stage = ("portfolio_context", "role_and_choice", "principle_cs", "boundary_transfer")[followup]
    else:
        stage = ("experience_context", "principle_cs", "boundary_transfer")[followup]
    policy = deepcopy(STAGES[stage])
    return {"plan_version": PLAN_VERSION, "block_id": f"S_{number:02d}",
        "root_question_code": f"S_{number:02d}_00", "question_code": code, "stage": stage,
        "topic": topic, "question_intent": intent, **policy,
        "secondary_criteria": ["logic", "consistency"] + (["adaptability"] if stage == "boundary_transfer" else []),
        "scope_rule": "실제 질문과 답변에서 관찰 가능한 기준만 평가한다.",
    }
