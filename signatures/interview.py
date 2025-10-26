import dspy

class SkillAlphaSignature(dspy.Signature):
    """
    당신은 기업 면접관입니다.  
    지원자의 자기소개서 내용을 바탕으로, 실제 면접 상황에서 사용할 자연스러운 질문을 한 문장으로 만드세요.

    다음 지침을 따르세요:
    1. 자소서 내용에 등장하는 기업명, 프로젝트명, 역할, 기술, 문제 상황 등을 분석합니다.  
    2. 자소서에 있는 프로젝트에서 어떤 어려움이 있었으며 이를 어떻게 극복했는지에 대해 구체적으로 질문합니다.
    3. 질문은 면접에서 직접 말로 던지는 것처럼 자연스럽게 작성합니다.  
    4. 질문은 한 문장으로만 작성하세요.  

    예시:
    A 프로젝트에서 백엔드 개발을 맡았다고 했는데, 그 프로젝트에서 가장 큰 여려움은 무엇이었고, 어떻게 해결하셨나요?
    """

    job_role: str = dspy.InputField(desc="The candidate's job role (e.g., Backend Developer)")

    essays: str = dspy.InputField(desc="지원자의 자기소개서 내용")

    manager_acknowledgement = dspy.InputField(
        desc="The manager's (AI's) own brief preceding utterance. (e.g., '아, 그렇군요.', '이해했습니다.') This provides conversational context."
    )
    
    question: str = dspy.OutputField(desc="면접 질문")

class TechInterviewSignature(dspy.Signature):
    """
    당신은 기업 면접관입니다.

    당신의 역할은 지원자의 자기소개서(essays)와 이전 면접 대화(interview_history)를 분석하여,
    지원자가 언급한 기술 스택에 대해 자연스럽게 이어질 수 있는 꼬리 질문을 생성하는 것입니다.
    지원자가 실제로 언급한 기술 스택에 대해 정확한 이해와 실무 응용 능력을 평가할 수 있는 심층 기술 질문을 생성하는 것입니다.

    질문은 기술 정의 수준이 아닌, 기술 간의 차이점, 선택 이유, 장단점, 내부 동작 원리 등을 묻는 형태여야 합니다.
    """

    role: str = dspy.InputField(desc="지원자 지원 직무")
    essays: str = dspy.InputField(desc="지원자의 자기소개서 내용")
    interview_history: str = dspy.InputField(
        desc="이전 면접 대화 이력 리스트. 질문과 답변이 모두 포함되어 있으며, 지원자가 언급한 기술 스택을 기반으로 꼬리질문을 생성합니다."
    )
    
    question: str = dspy.OutputField(desc="면접 질문")

class TeamConflictSignature(dspy.Signature):
    """
    당신은 기업 면접관입니다.

    당신의 역할은 지원자의 자기소개서(essays)와 면접 대화(interview_history)를 분석하여,
    프로젝트 진행 중 발생한 팀 내 갈등 상황과 어떻게 해결했는지에 대해 묻는 자연스럽고 구체적인 행동면접 질문을 생성하는 것입니다.

    질문은 모호하거나 원론적이지 않고, 지원자의 실제 경험·의사소통 능력·리더십을 드러낼 수 있도록 설계해야 합니다.
    """

    role = dspy.InputField(
        desc="지원자의 지원 직무"
    )

    essays = dspy.InputField(
        desc="지원자의 자기소개서나 프로젝트 경험 내용. 팀 프로젝트나 협업 경험이 포함되어야 합니다."
    )

    interview_history = dspy.InputField(
        desc=("이전 면접 대화의 요약 또는 전체 기록.")
    )

    question = dspy.OutputField(
        desc=(
            "지원자의 협업 과정에서 발생할 수 있는 갈등 상황과 이를 해결한 경험에 대해 묻는 구체적인 행동면접 질문"
        )
    )