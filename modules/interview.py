import dspy
from signatures.interview import SkillAlphaSignature, MangagerSignature

class Interview:
    job: str
    essays: str
    role: str

    def __init__(self, job: str, essays: str, role: str):
        self.job = job
        self.essays = essays
        self.role = role

    @staticmethod
    def manager(interview_history: list[str],state: int):
        if state != 0:
            history_str = "\n".join(interview_history)
            reaction_evaluator = dspy.Predict(MangagerSignature)
            reaction_response = reaction_evaluator(interview_history=history_str)
            
            reaction = reaction_response.reaction
        state+=1

        match state:
            case 1:
                question = Interview.skill_alpha(manager_acknowledgement=reaction)
                result = reaction + question
            case 2:
                result = ""
            case _:
                result = "인터뷰가 종료되었습니다."
        
        return {
            "result": result,
            "state": state
        }
    
    @staticmethod
    def skill_alpha(manager_acknowledgement: str) -> str:
        skill_alpha_evaluator = dspy.Predict(SkillAlphaSignature)
        skill_response = skill_alpha_evaluator(
            job=Interview.job,
            essays=Interview.essays,
            manager_acknowledgement=manager_acknowledgement
        )
        question = skill_response.question
        return question

