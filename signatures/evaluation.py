import dspy
from typing import Dict, Optional, Literal

RUBRIC = {
    "consistency": {
        4: "자기소개서·이전 답변과 자연스럽게 연결, 맥락 충돌 없음, 답변 전반에 걸쳐 안정된 흐름 유지",
        3: "대체로 자연스러운 흐름, 일부 세부 표현 불일치 있으나 전체 맥락에는 큰 영향 없음",
        2: "답변 간 모순이 드러나거나 맥락 연결이 약해, 설득력 저하",
        1: "자기소개서·이전 답변과 명확히 모순되거나 일관성 부족으로 신뢰도 저하",
    },
    "logic": {
        4: "주장-근거-사례가 명확히 연결, STAR 기법 등 구조적 틀을 완벽히 활용",
        3: "주장과 근거가 대체로 잘 연결, 구조적 설명이나 사례 제시가 부분적으로 부족",
        2: "주장은 있으나 근거가 약하거나 구조적 연결 부족, 논리적 흐름이 매끄럽지 않음",
        1: "주장·근거가 모호하거나 논리 전개 불명확, 설득력 부족",
    },
    "adaptability": {
        4: "질문의 의도를 정확히 파악, 예상치 못한 질문에도 침착·논리적으로 대응",
        3: "질문 의도는 대체로 파악, 예기치 못한 질문에도 무리 없이 답변 가능",
        2: "질문 의도 파악이 다소 부족, 돌발 질문 시 답변이 불완전하거나 흔들림",
        1: "질문 이해 부족, 예상 밖 질문에 당황하거나 답변이 크게 빗나감",
    },
    "technical": {
        4: "기술 원리·구조를 **구체적 예시와 함께** 깊이 있게 설명, 요구사항별로 **정확한 근거**를 들어 적절한 기술·도구 선택·설명",
        3: "필수 기술 개념·용도를 **정확히** 이해, **구체적인** 장단점 및 **논리적인** 선택 이유 제시",
        2: "기본 개념만 파악, **표면적인** 기술 비교·설명만 가능",
        1: "개념 이해 부족, 기술간 차이·적용 경험 **명백히** 부족, **부정확한 정보** 포함 시"
        '''
        주의사항:
        - 추상적이거나 일반적인 답변은 낮은 점수
        - 구체적 경험이나 예시 없는 답변은 감점
        - 기술적 오류가 있는 경우 즉시 낮은 점수 부여
        '''
    },
    "problem_solving": {
        4: "복잡한 문제를 체계/논리적으로 분석, 상세한 사례·결과까지 구체적 설명",
        3: "문제 핵심을 명확히 인식, 합리적 해결 과정 단계별로 설명",
        2: "표준적 방식 언급·설명, 깊이·논리 연결 다소 부족",
        1: "문제 접근 과정이 불분명하거나 논리적 설명 미흡",
    },
    "collaboration": {
        4: "팀 내 명확한 역할 및 주도적 경험, 의견 교환·갈등 조율/피드백 주도적 참여",
        3: "팀 프로젝트 실질적 협력, 관련 사례 설명, 명확한 정보 전달",
        2: "제한적 팀 경험, 의견 공유·피드백 제한적, 대화 소극적",
        1: "팀 경험 부족, 협업 과정 참여·의견 나눔 거의 없음",
    },
    "learning": {
        4: "최신 기술·방법론 능동적 학습, 실패 후 성장 경험/목표 구체 사례 제시",
        3: "필요 기술 빠르게 습득, 개선 피드백 수용, 자기주도 성장 노력 언급",
        2: "권장된 학습 주로 수행, 자기주도 개선·성장 경험 드묾",
        1: "자기주도 학습, 변화·성장 시도 부족",
    }
}


class ConsistencyEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {consistency}
    """.format(consistency=RUBRIC["consistency"])

    question: str = dspy.InputField(desc="면접 질문")
    answer: str = dspy.InputField(desc="지원자의 답변")

    consistency: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="일관성 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )

class LogicEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {logic}
    """.format(logic=RUBRIC["logic"])

    question: str = dspy.InputField(desc="면접 질문")
    answer: str = dspy.InputField(desc="지원자의 답변")

    logic: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="논리성 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )

class AdaptabilityEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {adaptability}
    """.format(adaptability=RUBRIC["adaptability"])

    question: str = dspy.InputField(desc="면접 질문")
    answer: str = dspy.InputField(desc="지원자의 답변")

    adaptability: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="적응력 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )

class TechnicalEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {technical}
    """.format(technical=RUBRIC["technical"])

    answer: str = dspy.InputField(desc="지원자의 답변")

    technical: Literal[1,2,3,4] = dspy.OutputField(
        desc="기술 역량 카테고리 점수 (1~4 중 선택) 및 근거. "
    )
    rationale: str = dspy.OutputField(
        desc="지원자의 답변에서 인용 가능한 단서를 포함하여 점수와 연결된 이유를 구체적으로 설명할 것"
    )

class ProblemSolvingEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {problem_solving}
    """.format(problem_solving=RUBRIC["problem_solving"])

    answer: str = dspy.InputField(desc="지원자의 답변")

    problem_solving: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="문제 해결 역량 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )

class CollaborationEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {collaboration}
    """.format(collaboration=RUBRIC["collaboration"])

    answer: str = dspy.InputField(desc="지원자의 답변")

    collaboration: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="협업 역량 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )

class LearningEvalSignature(dspy.Signature):
    """
    지원자의 답변을 다음 RUBRIC 기준으로 평가합니다.
    - 각 역량은 1~4점 척도로 평가
    - 반드시 답변 속 구체적 단서를 인용하여 점수를 근거(rationales)와 함께 제시
    - 최종 출력은 JSON 호환 구조
    - 평가 기준: {learning}
    """.format(learning=RUBRIC["learning"])

    answer: str = dspy.InputField(desc="지원자의 답변")

    learning: list[Literal[1,2,3,4],str] = dspy.OutputField(
        desc="학습 역량 카테고리 점수 (1~4 중 선택) 및 근거. "
             "지원자의 답변에서 인용 가능한 단서를 포함하여, "
             "점수와 연결된 이유를 구체적으로 설명할 것."
    )