import dspy


class InterviewPlannerSignature(dspy.Signature):
    """
    당신은 기업 면접 플래너입니다.

    지원자의 자기소개서, 직무, 이전 면접 기록, 현재 질문 슬롯을 바탕으로
    이번 질문에서 확인할 주제와 의도를 계획하세요.
    asked_questions와 asked_phase_questions에 있는 기존 질문과 동일하거나 의미가 거의 같은 질문은 다시 계획하지 마세요.

    인성/적성 재질문 슬롯에서는 이전 답변이 이전 질문의 의도와 맞는지 판단합니다.
    답변이 질문 의도와 다르거나 지나치게 회피적일 때만 should_retry를 True로 설정하세요.
    """

    role: str = dspy.InputField(desc="지원자의 지원 직무")
    essays: str = dspy.InputField(desc="지원자의 자기소개서 및 프로젝트 경험")
    current_question_code: str = dspy.InputField(desc="이번에 생성할 질문 코드")
    slot_type: str = dspy.InputField(
        desc="질문 슬롯 유형: technical_main, technical_followup, culture_main, culture_retry"
    )
    previous_question: str = dspy.InputField(desc="직전 면접 질문. 없으면 빈 문자열")
    previous_answer: str = dspy.InputField(desc="직전 면접 답변. 없으면 빈 문자열")
    asked_questions: str = dspy.InputField(desc="현재 세션에서 이미 생성한 전체 질문 목록")
    asked_phase_questions: str = dspy.InputField(desc="현재 질문 파트에서 이미 생성한 질문 목록. 중복 방지에 우선 사용")
    interview_history: str = dspy.InputField(desc="이전 면접 대화 기록")
    schwartz_groups: str = dspy.InputField(desc="Schwartz 가치군 정의와 4가지 성향 타입")

    should_retry: bool = dspy.OutputField(
        desc="인성/적성 재질문이 필요하면 True, 아니면 False. 기술 질문과 일반 질문에서는 False"
    )
    retry_reason: str = dspy.OutputField(desc="재질문이 필요한 이유. 필요 없으면 빈 문자열")
    focus_topic: str = dspy.OutputField(desc="이번 질문에서 집중할 기술/경험/행동 주제")
    schwartz_group: str = dspy.OutputField(desc="인성/적성 질문의 주요 가치군: A, B, C, D 또는 조합. 기술 질문이면 빈 문자열")
    schwartz_values: str = dspy.OutputField(desc="확인할 Schwartz 세부 가치. 기술 질문이면 빈 문자열")
    culture_type: str = dspy.OutputField(
        desc="연결되는 성향 타입: 공격적 혁신가, 포용적 혁신가, 전략적 수호자, 안정적 조력자 또는 빈 문자열"
    )
    question_intent: str = dspy.OutputField(desc="이번 질문으로 검증하려는 구체적인 의도")


class TechnicalQuestionGeneratorSignature(dspy.Signature):
    """
    당신은 기업 기술 면접관입니다.

    Planner가 정한 주제와 질문 의도를 바탕으로 지원자의 실무 이해도,
    선택 이유, 트레이드오프, 문제 해결 능력을 확인하는 질문을 한 문장으로 생성하세요.
    기술 정의만 묻는 질문은 피하고, 지원자가 어필한 경험과 연결하세요.
    asked_questions와 asked_phase_questions에 있는 질문과 동일하거나 의미가 거의 같은 질문은 생성하지 마세요.
    """

    role: str = dspy.InputField(desc="지원자의 지원 직무")
    essays: str = dspy.InputField(desc="지원자의 자기소개서 및 프로젝트 경험")
    current_question_code: str = dspy.InputField(desc="이번 질문 코드")
    slot_type: str = dspy.InputField(desc="technical_main 또는 technical_followup")
    asked_questions: str = dspy.InputField(desc="현재 세션에서 이미 생성한 전체 질문 목록")
    asked_phase_questions: str = dspy.InputField(desc="현재 기술 면접 파트에서 이미 생성한 질문 목록. 중복 방지에 우선 사용")
    interview_history: str = dspy.InputField(desc="이전 면접 대화 기록")
    focus_topic: str = dspy.InputField(desc="Planner가 정한 기술/경험 주제")
    question_intent: str = dspy.InputField(desc="Planner가 정한 질문 의도")

    question: str = dspy.OutputField(desc="면접에서 실제로 말할 자연스러운 한 문장 질문")


class CultureQuestionGeneratorSignature(dspy.Signature):
    """
    당신은 기업 인성/적성 면접관입니다.

    Schwartz 가치군과 Planner가 정한 질문 의도를 바탕으로 지원자의 가치관,
    협업 방식, 의사결정 기준, 조직 적응 방식을 확인하는 질문을 한 문장으로 생성하세요.
    특정 가치군을 직접 언급하지 말고, 실제 경험을 끌어낼 수 있게 질문하세요.
    asked_questions와 asked_phase_questions에 있는 질문과 동일하거나 의미가 거의 같은 질문은 생성하지 마세요.
    """

    role: str = dspy.InputField(desc="지원자의 지원 직무")
    essays: str = dspy.InputField(desc="지원자의 자기소개서 및 프로젝트 경험")
    current_question_code: str = dspy.InputField(desc="이번 질문 코드")
    asked_questions: str = dspy.InputField(desc="현재 세션에서 이미 생성한 전체 질문 목록")
    asked_phase_questions: str = dspy.InputField(desc="현재 인성/적성 면접 파트에서 이미 생성한 질문 목록. 중복 방지에 우선 사용")
    interview_history: str = dspy.InputField(desc="이전 면접 대화 기록")
    schwartz_groups: str = dspy.InputField(desc="Schwartz 가치군 정의와 4가지 성향 타입")
    schwartz_group: str = dspy.InputField(desc="Planner가 정한 주요 가치군")
    schwartz_values: str = dspy.InputField(desc="Planner가 정한 세부 Schwartz 가치")
    culture_type: str = dspy.InputField(desc="Planner가 연결한 성향 타입")
    question_intent: str = dspy.InputField(desc="Planner가 정한 질문 의도")

    question: str = dspy.OutputField(desc="면접에서 실제로 말할 자연스러운 한 문장 질문")


class RetryQuestionGeneratorSignature(dspy.Signature):
    """
    당신은 기업 인성/적성 면접관입니다.

    이전 답변이 질문 의도와 어긋났을 때 같은 의도를 더 명확하고 좁게 다시 묻는
    재질문을 한 문장으로 생성하세요. 지원자를 몰아붙이지 말고, 답변해야 할 경험과
    기준을 분명히 안내하는 방식으로 질문하세요.
    단, 이전 질문을 그대로 반복하지 말고 표현과 초점을 더 구체화하세요.
    """

    role: str = dspy.InputField(desc="지원자의 지원 직무")
    previous_question: str = dspy.InputField(desc="직전 인성/적성 질문")
    previous_answer: str = dspy.InputField(desc="직전 답변")
    asked_questions: str = dspy.InputField(desc="현재 세션에서 이미 생성한 전체 질문 목록")
    asked_phase_questions: str = dspy.InputField(desc="현재 인성/적성 면접 파트에서 이미 생성한 질문 목록. 중복 방지에 우선 사용")
    retry_reason: str = dspy.InputField(desc="Planner가 판단한 재질문 사유")
    schwartz_group: str = dspy.InputField(desc="확인하려는 Schwartz 가치군")
    schwartz_values: str = dspy.InputField(desc="확인하려는 Schwartz 세부 가치")
    question_intent: str = dspy.InputField(desc="유지해야 하는 원래 질문 의도")

    question: str = dspy.OutputField(desc="같은 의도를 더 명확히 묻는 한 문장 재질문")
