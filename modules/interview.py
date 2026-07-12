import asyncio
import dspy
from sqlalchemy.orm import Session
from enum import IntEnum
from typing import Optional

from signatures.interview import SkillAlphaSignature, TechInterviewSignature, TeamConflictSignature
from models.schemas import InterviewResponse, InterviewHistoryEntry
from models.database import InterviewSession

class InterviewState(IntEnum):
    """
    인터뷰 진행 상태를 정의.

    state는 "이번 요청에서 생성할 질문"을 의미한다.
    READY(0)는 첫 기술 메인 질문으로 진입하기 위한 초기 상태다.
    """
    READY = 0

    TECH_01_MAIN = 100
    TECH_01_FOLLOWUP_01 = 101
    TECH_01_FOLLOWUP_02 = 102
    TECH_01_FOLLOWUP_03 = 103

    TECH_02_MAIN = 200
    TECH_02_FOLLOWUP_01 = 201
    TECH_02_FOLLOWUP_02 = 202
    TECH_02_FOLLOWUP_03 = 203

    TECH_03_MAIN = 300
    TECH_03_FOLLOWUP_01 = 301
    TECH_03_FOLLOWUP_02 = 302
    TECH_03_FOLLOWUP_03 = 303

    CULTURE_01_MAIN = 400
    CULTURE_01_FOLLOWUP_01 = 401

    CULTURE_02_MAIN = 500
    CULTURE_02_FOLLOWUP_01 = 501

    INTERVIEW_END = 900
    COMPLETED = 999


INTERVIEW_FLOW = {
    InterviewState.READY: InterviewState.TECH_01_FOLLOWUP_01,
    InterviewState.TECH_01_MAIN: InterviewState.TECH_01_FOLLOWUP_01,
    InterviewState.TECH_01_FOLLOWUP_01: InterviewState.TECH_01_FOLLOWUP_02,
    InterviewState.TECH_01_FOLLOWUP_02: InterviewState.TECH_01_FOLLOWUP_03,
    InterviewState.TECH_01_FOLLOWUP_03: InterviewState.TECH_02_MAIN,
    InterviewState.TECH_02_MAIN: InterviewState.TECH_02_FOLLOWUP_01,
    InterviewState.TECH_02_FOLLOWUP_01: InterviewState.TECH_02_FOLLOWUP_02,
    InterviewState.TECH_02_FOLLOWUP_02: InterviewState.TECH_02_FOLLOWUP_03,
    InterviewState.TECH_02_FOLLOWUP_03: InterviewState.TECH_03_MAIN,
    InterviewState.TECH_03_MAIN: InterviewState.TECH_03_FOLLOWUP_01,
    InterviewState.TECH_03_FOLLOWUP_01: InterviewState.TECH_03_FOLLOWUP_02,
    InterviewState.TECH_03_FOLLOWUP_02: InterviewState.TECH_03_FOLLOWUP_03,
    InterviewState.TECH_03_FOLLOWUP_03: InterviewState.CULTURE_01_MAIN,
    InterviewState.CULTURE_01_MAIN: InterviewState.CULTURE_01_FOLLOWUP_01,
    InterviewState.CULTURE_01_FOLLOWUP_01: InterviewState.CULTURE_02_MAIN,
    InterviewState.CULTURE_02_MAIN: InterviewState.CULTURE_02_FOLLOWUP_01,
    InterviewState.CULTURE_02_FOLLOWUP_01: InterviewState.INTERVIEW_END,
    InterviewState.INTERVIEW_END: InterviewState.COMPLETED,
    InterviewState.COMPLETED: InterviewState.COMPLETED,
}


STATE_TO_QUESTION_CODE = {
    InterviewState.READY: "S_01_00",
    InterviewState.TECH_01_MAIN: "S_01_00",
    InterviewState.TECH_01_FOLLOWUP_01: "S_01_01",
    InterviewState.TECH_01_FOLLOWUP_02: "S_01_02",
    InterviewState.TECH_01_FOLLOWUP_03: "S_01_03",
    InterviewState.TECH_02_MAIN: "S_02_00",
    InterviewState.TECH_02_FOLLOWUP_01: "S_02_01",
    InterviewState.TECH_02_FOLLOWUP_02: "S_02_02",
    InterviewState.TECH_02_FOLLOWUP_03: "S_02_03",
    InterviewState.TECH_03_MAIN: "S_03_00",
    InterviewState.TECH_03_FOLLOWUP_01: "S_03_01",
    InterviewState.TECH_03_FOLLOWUP_02: "S_03_02",
    InterviewState.TECH_03_FOLLOWUP_03: "S_03_03",
    InterviewState.CULTURE_01_MAIN: "C_01_00",
    InterviewState.CULTURE_01_FOLLOWUP_01: "C_01_01",
    InterviewState.CULTURE_02_MAIN: "C_02_00",
    InterviewState.CULTURE_02_FOLLOWUP_01: "C_02_01",
    InterviewState.INTERVIEW_END: "E_00_00",
    InterviewState.COMPLETED: "E_00_00",
}

QUESTION_CODE_TO_STATE = {
    "S_01_00": InterviewState.TECH_01_MAIN,
    "S_01_01": InterviewState.TECH_01_FOLLOWUP_01,
    "S_01_02": InterviewState.TECH_01_FOLLOWUP_02,
    "S_01_03": InterviewState.TECH_01_FOLLOWUP_03,
    "S_02_00": InterviewState.TECH_02_MAIN,
    "S_02_01": InterviewState.TECH_02_FOLLOWUP_01,
    "S_02_02": InterviewState.TECH_02_FOLLOWUP_02,
    "S_02_03": InterviewState.TECH_02_FOLLOWUP_03,
    "S_03_00": InterviewState.TECH_03_MAIN,
    "S_03_01": InterviewState.TECH_03_FOLLOWUP_01,
    "S_03_02": InterviewState.TECH_03_FOLLOWUP_02,
    "S_03_03": InterviewState.TECH_03_FOLLOWUP_03,
    "C_01_00": InterviewState.CULTURE_01_MAIN,
    "C_01_01": InterviewState.CULTURE_01_FOLLOWUP_01,
    "C_02_00": InterviewState.CULTURE_02_MAIN,
    "C_02_01": InterviewState.CULTURE_02_FOLLOWUP_01,
    "E_00_00": InterviewState.INTERVIEW_END,
}


def state_for_next_question(last_question_code: Optional[str]) -> InterviewState:
    if last_question_code is None:
        return InterviewState.READY

    answered_state = QUESTION_CODE_TO_STATE.get(last_question_code)
    if answered_state is None:
        raise ValueError(f"Invalid interview question code: {last_question_code}")
    return INTERVIEW_FLOW[answered_state]


def question_code_for_state(state: int) -> str:
    interview_state = InterviewState(state)
    try:
        return STATE_TO_QUESTION_CODE[interview_state]
    except KeyError as exc:
        raise ValueError(f"Interview state cannot be converted to question code: {state}") from exc


TECH_MAIN_STATES = {
    InterviewState.READY,
    InterviewState.TECH_01_MAIN,
    InterviewState.TECH_02_MAIN,
    InterviewState.TECH_03_MAIN,
}

TECH_FOLLOWUP_STATES = {
    InterviewState.TECH_01_FOLLOWUP_01,
    InterviewState.TECH_01_FOLLOWUP_02,
    InterviewState.TECH_01_FOLLOWUP_03,
    InterviewState.TECH_02_FOLLOWUP_01,
    InterviewState.TECH_02_FOLLOWUP_02,
    InterviewState.TECH_02_FOLLOWUP_03,
    InterviewState.TECH_03_FOLLOWUP_01,
    InterviewState.TECH_03_FOLLOWUP_02,
    InterviewState.TECH_03_FOLLOWUP_03,
}

CULTURE_MAIN_STATES = {
    InterviewState.CULTURE_01_MAIN,
    InterviewState.CULTURE_02_MAIN,
}

CULTURE_FOLLOWUP_STATES = {
    InterviewState.CULTURE_01_FOLLOWUP_01,
    InterviewState.CULTURE_02_FOLLOWUP_01,
}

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

    async def manager(self, interview_history: list[InterviewHistoryEntry], state: int) -> InterviewResponse:
        current_state = self._coerce_state(state)
        history_str = self._format_history(interview_history)

        if self.session_id is None and current_state != InterviewState.COMPLETED:
            await self._run_sync_task(self._create_new_session)

        final_question = await self._generate_question(current_state, history_str)
        next_state = INTERVIEW_FLOW[current_state]

        response = InterviewResponse(
            result=final_question,
            state=int(next_state),
            session_id=self.session_id,
        )
        print(current_state, "--->", next_state)
        return response

    async def generate_question_by_state(self, state: int, history_str: str) -> str:
        current_state = self._coerce_state(state)
        return await self._generate_question(current_state, history_str)

    def _coerce_state(self, state: int) -> InterviewState:
        try:
            return InterviewState(state)
        except ValueError as exc:
            raise ValueError(f"Invalid interview state: {state}") from exc

    def _format_history(self, interview_history) -> str:
        history = []
        for entry in interview_history or []:
            history.append(f"Q: {entry.question}")
            history.append(f"A: {entry.answer}")
        return "\n".join(history)

    async def _generate_question(self, state: InterviewState, history_str: str) -> str:
        if state in TECH_MAIN_STATES:
            opening = self._tech_opening(state)
            question = await asyncio.wait_for(
                self._run_sync_task(self.skill_alpha, opening, history_str),
                timeout=30.0,
            )
            return f"{opening} {question}"

        if state in TECH_FOLLOWUP_STATES:
            prompted_history = self._with_instruction(
                history_str,
                "방금 지원자의 답변을 바탕으로 실제 면접처럼 더 깊게 확인하는 기술 꼬리질문을 한 문장으로 생성하세요.",
            )
            question = await asyncio.wait_for(
                self._run_sync_task(self.tech_interview, prompted_history),
                timeout=30.0,
            )
            return question

        if state in CULTURE_MAIN_STATES:
            opening = self._culture_opening(state)
            prompted_history = self._with_instruction(
                history_str,
                "이전 질문과 중복되지 않게 지원자의 협업 방식, 갈등 해결, 책임감, 성장 태도를 볼 수 있는 컬처핏 질문을 한 문장으로 생성하세요.",
            )
            question = await asyncio.wait_for(
                self._run_sync_task(self.team_conflict, prompted_history),
                timeout=30.0,
            )
            return f"{opening} {question}"

        if state in CULTURE_FOLLOWUP_STATES:
            prompted_history = self._with_instruction(
                history_str,
                "방금 지원자의 답변을 바탕으로 행동의 이유, 본인의 역할, 배운 점을 더 구체적으로 묻는 컬처핏 꼬리질문을 한 문장으로 생성하세요.",
            )
            question = await asyncio.wait_for(
                self._run_sync_task(self.team_conflict, prompted_history),
                timeout=30.0,
            )
            return question

        if state == InterviewState.INTERVIEW_END:
            return "모든 인터뷰가 종료되었습니다. 수고하셨습니다."

        return "이미 종료된 면접입니다."

    def _tech_opening(self, state: InterviewState) -> str:
        if state in {InterviewState.READY, InterviewState.TECH_01_MAIN}:
            return f"{self.name}님 안녕하세요. 기술 면접을 시작하겠습니다."
        return "좋습니다. 다음 기술 주제로 넘어가겠습니다."

    def _culture_opening(self, state: InterviewState) -> str:
        if state == InterviewState.CULTURE_01_MAIN:
            return f"{self.name}님, 이제 컬처핏 면접을 시작하겠습니다."
        return "다음 컬처핏 질문으로 넘어가겠습니다."

    def _with_instruction(self, history_str: str, instruction: str) -> str:
        if history_str:
            return f"[면접관 지침]\n{instruction}\n\n[이전 면접 기록]\n{history_str}"
        return f"[면접관 지침]\n{instruction}"

    def _clean_question(self, question: str) -> str:
        cleaned = (question or "").strip()
        if not cleaned:
            raise RuntimeError("LLM returned an empty interview question.")
        return cleaned
    
    async def _run_sync_task(self, func, *args, **kwargs):
        """
        Blocking I/O (LLM 호출, 동기 DB 등)를 별도 스레드에서 실행
        """
        return await asyncio.to_thread(func, *args, **kwargs)
    
    def skill_alpha(self, manager_acknowledgement: str, interview_history: str = "") -> str:
        skill_alpha_evaluator = dspy.Predict(SkillAlphaSignature)
        essays = self.essays or ""
        if interview_history:
            essays = (
                f"{essays}\n\n"
                "[이전 면접 기록]\n"
                f"{interview_history}\n\n"
                "[면접관 지침]\n"
                "이전 질문과 중복되지 않는 새로운 기술 주제를 골라 질문하세요."
            )
        skill_response = skill_alpha_evaluator(
            job_role=self.role or self.job,
            essays=essays,
            manager_acknowledgement=manager_acknowledgement
        )
        question = skill_response.question
        return self._clean_question(question)

    def tech_interview(self, interview_history: str) -> str:
        tech_interview_evaluator = dspy.ChainOfThought(TechInterviewSignature)
        tech_response = tech_interview_evaluator(
            role=self.role,
            essays=self.essays or "",
            interview_history=interview_history
        )
        print(tech_response)
        question = tech_response.question
        return self._clean_question(question)
        
    def team_conflict(self, interview_history: str) -> str:
        team_conflict_evaluator = dspy.ChainOfThought(TeamConflictSignature)
        conflict_response = team_conflict_evaluator(
            role=self.role,
            essays=self.essays or "",
            interview_history=interview_history
        )
        question = conflict_response.question
        return self._clean_question(question)
