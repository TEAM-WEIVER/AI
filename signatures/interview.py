import dspy

class SkillAlphaSignature(dspy.Signature):
    """
    당신은 기업 면접관입니다.  
    지원자의 자기소개서 내용을 바탕으로, 실제 면접 상황에서 사용할 자연스러운 질문을 한 문장으로 만드세요.

    다음 지침을 따르세요:
    1. 자소서 내용에 등장하는 기업명, 프로젝트명, 역할, 기술, 문제 상황 등을 분석합니다.  
    2. 다음 예시 문장을 기본 틀로 하되, 지원자의 구체적인 경험에 맞게 자연스럽게 변형합니다:
    ➜ "A 기업에서 진행한 B 프로젝트에서 어떤 역할을 맡았고, 어떤 어려움이 있었으며 이를 어떻게 극복했나요?" 
    3. 질문은 면접에서 직접 말로 던지는 것처럼 자연스럽게 작성합니다.  
    4. 질문은 한 문장으로만 작성하세요.  
    """

    job_role: str = dspy.InputField(desc="The candidate's job role (e.g., Backend Developer)")

    essays: str = dspy.InputField(desc="지원자의 자기소개서 내용")

    manager_acknowledgement = dspy.InputField(
        desc="The manager's (AI's) own brief preceding utterance. (e.g., '아, 그렇군요.', '이해했습니다.') This provides conversational context."
    )
    
    question: str = dspy.OutputField(desc="면접 질문")

class MangagerSignature(dspy.Signature):
    """
    당신은 기업 면접관입니다.  
    자연스러운 대화 흐름을 위해 인터뷰 대화 이력을 보고 다음 질문을 물어보기전 반응을 준비합니다.
    당신의 리액션 뒤에는 면접 질문이 이어질 것입니다.
    """

    interview_history: str = dspy.InputField(desc="이전 면접 대화 이력 리스트")

    reaction: str = dspy.OutputField(desc="대화 흐름에 맞는 면접관의 반응 ex) '아 그렇군요', '이해했습니다', '다음 질문으로 넘어가겠습니다.'")
