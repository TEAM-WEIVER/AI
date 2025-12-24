import asyncio
import dspy
from sqlalchemy.orm import Session
from enum import IntEnum

from signatures.interview import SkillAlphaSignature, TechInterviewSignature, TeamConflictSignature
from models.schemas import InterviewResponse, InterviewHistoryEntry
from models.database import InterviewSession

class InterviewState(IntEnum):
    """
    인터뷰 진행 상태를 정의
    """
    READY = 0                  # 인터뷰 시작 전 / 초기화
    TECH_SESSION_END = 1       # 기술 면접 종료 안내
    BEHAVIORAL_INTRO = 777     # 인성 면접 시작 멘트 및 전환
    BEHAVIORAL_SESSION_END = 2 # 인성 면접 종료 안내
    COMPLETED = 999            # 모든 인터뷰 종료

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

    async def manager(self,interview_history: list[InterviewHistoryEntry],state: int) -> InterviewResponse:
        if state != 0:
            history_str = []
            for entry in interview_history:
                history_str.append(f"Q: {entry.question}")
                history_str.append(f"A: {entry.answer}")
            history_str="\n".join(history_str)

        match state:
            case InterviewState.READY:
                if self.session_id is None:
                        await self._run_sync_task(self._create_new_session)
        
                # 실제 질문 생성 예시
                # opening = f"{self.name}님 안녕하세요 면접을 시작하겠습니다."
                # question = await asyncio.wait_for(
                #         self._run_sync_task(self.skill_alpha, opening),
                #         timeout=15.0 
                #     )
                # final_question = opening + question

                # 데모용 질문(질문 통일)
                final_question = f"{self.name}님 안녕하세요 면접을 시작하겠습니다. 자소서에 있는 프로젝트 중 본인이 직접 설계한 시스템 또는 기능 구조를 간단히 설명해 주세요. 왜 그 구조를 선택했나요 대안과 비교했을 때 장단점은 무엇이었나요?"
                next_state=InterviewState.TECH_SESSION_END

            case InterviewState.TECH_SESSION_END:
                final_question = "기술 인터뷰가 종료되었습니다."
                next_state=InterviewState.BEHAVIORAL_INTRO

            case InterviewState.BEHAVIORAL_SESSION_END:
                final_question = "모든 인터뷰가 종료되었습니다. 수고하셨습니다."
                next_state=InterviewState.COMPLETED

            case InterviewState.BEHAVIORAL_INTRO:
                final_question = f"{self.name}님 인성 면접을 시작하겠습니다. 기존에 해오던 방식과 완전히 다른, 본인의 아이디어로 새로운 변화를 시도하여 성공하거나 혹은 실패했던 경험에 대해 이야기해주세요"
                next_state=InterviewState.BEHAVIORAL_SESSION_END

            case InterviewState.COMPLETED:
                final_question = None
                        
        response = InterviewResponse(result=final_question, state=next_state, session_id=self.session_id)
        print(state,"--->",next_state)
        return response
    
    async def _run_sync_task(self, func, *args, **kwargs):
        """
        Blocking I/O (LLM 호출, 동기 DB 등)를 별도 스레드에서 실행
        """
        return await asyncio.to_thread(func, *args, **kwargs)
    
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