import dspy

from signatures.interview import SkillAlphaSignature, TechInterviewSignature, TeamConflictSignature
from models.schemas import InterviewResponse
from models.evaluation import EvaluationTask
from modules.extract import InterviewExtractionModule

class Interview:
    job: str
    essays: str
    role: str
    name: str
    session_id: int

    def __init__(self,session_id: int, job: str, essays: str, role: str, name: str):
        self.job = job
        self.essays = essays
        self.role = role
        self.name = name
        self.session_id = session_id

    def manager(self,interview_history: list[str],state: int) -> InterviewResponse:
        eval_question = interview_history[-1]
        eval_answer = interview_history[-1]
        history_text = "\n".join(interview_history)

        match state:
            case 0:
                opening = f"{self.name}님 안녕하세요 면접을 시작하겠습니다."
                question = self.skill_alpha(manager_acknowledgement=opening)
                final_question = opening + question
            case 1:
                final_question = self.tech_interview(interview_history=history_text)
                skill_list = InterviewExtractionModule.skill(eval_question,eval_answer)
                evaluation_task = EvaluationTask(
                    session_id=self.session_id,
                    question=eval_question,
                    answer=eval_answer,
                    criteria=[B,E,F]
                )
            case 2:
                final_question = self.team_conflict(interview_history=history_text)
                evaluation_task = EvaluationTask(
                    session_id=self.session_id,
                    question=eval_question,
                    answer=eval_answer,
                    criteria=[D]
                )
            case 3:
                final_question = "인터뷰가 종료되었습니다."
        state+=1
        return InterviewResponse(result=final_question, state=state, evaluation_task=evaluation_task)
    
    def skill_alpha(self, manager_acknowledgement: str) -> str:
        skill_alpha_evaluator = dspy.Predict(SkillAlphaSignature)
        skill_response = skill_alpha_evaluator(
            job=self.job,
            essays=self.essays,
            manager_acknowledgement=manager_acknowledgement
        )
        question = skill_response.question
        return question

    def tech_interview(self, interview_history: str) -> str:
        tech_interview_evaluator = dspy.ChainOfThought(TechInterviewSignature)
        tech_response = tech_interview_evaluator(
            role=self.role,
            essays=self.essays,
            interview_history=interview_history
        )
        print(tech_response)
        question = tech_response.question
        return question
        
    def team_conflict(self, interview_history: str) -> str:
        team_conflict_evaluator = dspy.ChainOfThought(TeamConflictSignature)
        conflict_response = team_conflict_evaluator(
            role=self.role,
            essays=self.essays,
            interview_history=interview_history
        )
        question = conflict_response.question
        return question