import dspy
from sqlalchemy.orm import Session

from signatures.interview import SkillAlphaSignature, TechInterviewSignature, TeamConflictSignature
from models.schemas import InterviewResponse, InterviewHistoryEntry
from models.evaluation import EvaluationTask, CriteriaOptions
from models.database import InterviewSession
from modules.extract import InterviewExtractionModule

class Interview:

    def __init__(self, db: Session, session_id: int, job: str, essays: str, role: str, name: str, user_id: int):
        self.db = db
        self.job = job
        self.essays = essays
        self.role = role
        self.name = name
        self.session_id = session_id
        self.user_id = user_id
    
    def _create_new_session(self) -> int:
        new_session = InterviewSession(user_id=self.user_id)
        self.db.add(new_session)
        self.db.commit()
        self.db.refresh(new_session)
        self.session_id = new_session.id
        return self.session_id

    def manager(self,interview_history: list[InterviewHistoryEntry],state: int) -> (InterviewResponse,EvaluationTask):
        if state != 0:
            eval_question = interview_history[-1].question
            eval_answer = interview_history[-1].answer
            history_str = []
            for entry in interview_history:
                history_str.append(f"Q: {entry.question}")
                history_str.append(f"A: {entry.answer}")
            history_str="\n".join(history_str)

        match state:
            case 0:
                if self.session_id is None:
                        self.session_id = self._create_new_session()
                opening = f"{self.name}님 안녕하세요 면접을 시작하겠습니다."
                question = self.skill_alpha(manager_acknowledgement=opening)
                final_question = opening + question
                evaluation_task = None
                next_state=1
            case 1:
                final_question = self.tech_interview(interview_history=history_str)
                skill_list = InterviewExtractionModule.skill(eval_question,eval_answer)
                evaluation_task = EvaluationTask(
                    session_id=self.session_id,
                    question=eval_question,
                    answer=eval_answer,
                    criteria=[
                        CriteriaOptions.B, 
                        CriteriaOptions.D, 
                        CriteriaOptions.E
                    ],
                    role=self.role
                )
                next_state=2
            case 2:
                final_question = self.team_conflict(interview_history=history_str)
                evaluation_task = EvaluationTask(
                    session_id=self.session_id,
                    question=eval_question,
                    answer=eval_answer,
                    criteria=[
                        CriteriaOptions.A,
                        CriteriaOptions.D,
                        CriteriaOptions.F
                    ],
                    role=self.role
                )
                next_state=3
            case 3:
                final_question = "인터뷰가 종료되었습니다."
                evaluation_task = EvaluationTask(
                    session_id=self.session_id,
                    question=eval_question,
                    answer=eval_answer,
                    criteria=[
                        CriteriaOptions.C,
                        CriteriaOptions.D,
                        CriteriaOptions.E
                    ],
                    role=self.role
                )
                next_state=999
            
            case 999:
                final_question = None
                evaluation_task = None
                        
        response = InterviewResponse(result=final_question, state=next_state, session_id=self.session_id)
        return response, evaluation_task
    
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