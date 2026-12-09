import asyncio
from dataclasses import dataclass
from contextlib import contextmanager
import json
from typing import Optional

import dspy
from sqlalchemy.orm import Session

from signatures.interview import (
    CultureQuestionGeneratorSignature,
    InterviewPlannerSignature,
    RetryQuestionGeneratorSignature,
    TechnicalQuestionGeneratorSignature,
)
from models.schemas import InterviewResponse, InterviewHistoryEntry
from models.database import InterviewSession
from modules.llm import use_fast_lm, use_reasoning_lm
from modules.assessment_policy import assessment_plan


@contextmanager
def _planner_lm_context():
    from modules.interview_adapter import PlannerJSONAdapter
    with use_reasoning_lm(), dspy.context(adapter=PlannerJSONAdapter()):
        yield


TECHNICAL_MAIN_QUESTION_COUNT = 3
TECHNICAL_FOLLOWUP_QUESTION_COUNT = 2
PORTFOLIO_FOLLOWUP_QUESTION_COUNT = 3
CULTURE_MAIN_QUESTION_COUNT = 3
CULTURE_RETRY_LIMIT = 1

END_QUESTION_CODE = "E_00_00"

SCHWARTZ_GROUPS = """
A. 자율·혁신군
- 자기방향성
- 자극추구
- 쾌락주의

B. 성과·영향군
- 성취
- 권력

C. 안정·질서군
- 안전
- 전통
- 순응

D. 관계·공동체군
- 호의
- 보편주의

성향 타입
- A + B = 공격적 혁신가: 주도적으로 판을 흔들고 결과로 증명함
- A + D = 포용적 혁신가: 사람 중심의 변화를 추구하며 협력을 이끎
- C + B = 전략적 수호자: 정해진 체계 안에서 효율을 극대화함
- C + D = 안정적 조력자: 조직의 질서와 구성원의 화합을 지킴
""".strip()


@dataclass(frozen=True)
class QuestionSlot:
    code: str
    phase: str
    slot_type: str
    question_number: int
    followup_number: int = 0
    retry_number: int = 0

    @property
    def is_retry(self) -> bool:
        return self.retry_number > 0


def _technical_code(question_number: int, followup_number: int = 0) -> str:
    return f"S_{question_number:02d}_{followup_number:02d}"


def _culture_code(question_number: int) -> str:
    return f"C_{question_number:02d}_00"


def _culture_retry_code(question_number: int, retry_number: int = 1) -> str:
    return f"C_{question_number:02d}_R{retry_number}"


def _build_regular_slots(technical_count: int = TECHNICAL_MAIN_QUESTION_COUNT,
                         portfolio_question_number: int | None = None) -> list[QuestionSlot]:
    if not isinstance(technical_count,int) or isinstance(technical_count,bool) or not 1<=technical_count<=30:
        raise ValueError("Technical question count must be between 1 and 30.")
    if portfolio_question_number is not None and (type(portfolio_question_number) is not int
            or not 1 <= portfolio_question_number <= technical_count):
        raise ValueError("Portfolio question number must be a technical question slot.")
    slots = []
    for question_number in range(1, technical_count + 1):
        slots.append(
            QuestionSlot(
                code=_technical_code(question_number),
                phase="technical",
                slot_type="technical_main",
                question_number=question_number,
            )
        )
        followups = PORTFOLIO_FOLLOWUP_QUESTION_COUNT if question_number == portfolio_question_number else TECHNICAL_FOLLOWUP_QUESTION_COUNT
        for followup_number in range(1, followups + 1):
            slots.append(
                QuestionSlot(
                    code=_technical_code(question_number, followup_number),
                    phase="technical",
                    slot_type="technical_followup",
                    question_number=question_number,
                    followup_number=followup_number,
                )
            )

    for question_number in range(1, CULTURE_MAIN_QUESTION_COUNT + 1):
        slots.append(
            QuestionSlot(
                code=_culture_code(question_number),
                phase="culture",
                slot_type="culture_main",
                question_number=question_number,
            )
        )

    return slots


REGULAR_SLOTS = _build_regular_slots()
REGULAR_SLOT_BY_CODE = {slot.code: slot for slot in REGULAR_SLOTS}
NEXT_REGULAR_CODE_BY_CODE = {
    slot.code: REGULAR_SLOTS[index + 1].code if index + 1 < len(REGULAR_SLOTS) else END_QUESTION_CODE
    for index, slot in enumerate(REGULAR_SLOTS)
}
NEXT_REGULAR_CODE_BY_CODE[END_QUESTION_CODE] = END_QUESTION_CODE

LEGACY_STATE_TO_CODE = {0: REGULAR_SLOTS[0].code}
for slot in REGULAR_SLOTS:
    if slot.phase == "technical":
        LEGACY_STATE_TO_CODE[(slot.question_number * 100) + slot.followup_number] = slot.code
    else:
        legacy_question_number = TECHNICAL_MAIN_QUESTION_COUNT + slot.question_number
        LEGACY_STATE_TO_CODE[legacy_question_number * 100] = slot.code
LEGACY_STATE_TO_CODE[900] = END_QUESTION_CODE
LEGACY_STATE_TO_CODE[999] = END_QUESTION_CODE

LEGACY_CODE_TO_STATE = {code: state for state, code in LEGACY_STATE_TO_CODE.items()}


def _retry_slot_for_code(question_code: str) -> QuestionSlot:
    base_slot = REGULAR_SLOT_BY_CODE[question_code]
    return QuestionSlot(
        code=_culture_retry_code(base_slot.question_number),
        phase="culture",
        slot_type="culture_retry",
        question_number=base_slot.question_number,
        retry_number=1,
    )


def _base_code_for_retry(question_code: str) -> Optional[str]:
    parts = question_code.split("_")
    if len(parts) == 3 and parts[0] == "C" and parts[1].isdigit() and parts[2] == "R1":
        return f"C_{parts[1]}_00"
    return None


def _slot_for_code(question_code: str, technical_count: int = TECHNICAL_MAIN_QUESTION_COUNT,
                   portfolio_question_number: int | None = None) -> QuestionSlot:
    slots = {s.code: s for s in _build_regular_slots(technical_count, portfolio_question_number)}
    if question_code in slots:
        return slots[question_code]

    base_code = _base_code_for_retry(question_code)
    if base_code in REGULAR_SLOT_BY_CODE:
        return _retry_slot_for_code(base_code)

    raise ValueError(f"Invalid interview question code: {question_code}")


def _can_retry_culture_answer(last_question_code: Optional[str]) -> bool:
    if CULTURE_RETRY_LIMIT < 1 or not last_question_code:
        return False
    if _base_code_for_retry(last_question_code):
        return False

    slot = REGULAR_SLOT_BY_CODE.get(last_question_code)
    return bool(slot and slot.slot_type == "culture_main")


def state_for_next_question(last_question_code: Optional[str]) -> str:
    return next_regular_question_code(last_question_code)


def question_code_for_state(state: int | str, technical_count: int = TECHNICAL_MAIN_QUESTION_COUNT,
                            portfolio_question_number: int | None = None) -> str:
    if isinstance(state, str):
        _slot_for_code(state, technical_count, portfolio_question_number) if state != END_QUESTION_CODE else None
        return state

    try:
        if portfolio_question_number is not None and int(state) == portfolio_question_number * 100 + 3:
            return _technical_code(portfolio_question_number, 3)
        return LEGACY_STATE_TO_CODE[int(state)]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Interview state cannot be converted to question code: {state}") from exc


def next_regular_question_code(last_question_code: Optional[str], technical_count: int = TECHNICAL_MAIN_QUESTION_COUNT,
                               portfolio_question_number: int | None = None) -> str:
    if last_question_code is None:
        return REGULAR_SLOTS[0].code

    base_code = _base_code_for_retry(last_question_code) or last_question_code
    if technical_count!=TECHNICAL_MAIN_QUESTION_COUNT or portfolio_question_number is not None:
        slots=_build_regular_slots(technical_count, portfolio_question_number)
        mapping={s.code:slots[i+1].code if i+1<len(slots) else END_QUESTION_CODE for i,s in enumerate(slots)}
        mapping[END_QUESTION_CODE]=END_QUESTION_CODE
    else:
        mapping=NEXT_REGULAR_CODE_BY_CODE
    try:
        return mapping[base_code]
    except KeyError as exc:
        raise ValueError(f"Invalid interview question code: {last_question_code}") from exc


def legacy_state_for_code(question_code: str) -> int:
    base_code = _base_code_for_retry(question_code) or question_code
    if base_code == "S_03_03":
        return 303
    return LEGACY_CODE_TO_STATE.get(base_code, 999)


POSTING_PROBE_INTENT = "서류에 근거가 없는 요건이다. 경험을 단정하지 말고 원리나 비슷한 경험에서 시작한다."


class Interview:
    def __init__(self, db: Session, session_id: int, job: str, essays: str, role: str, name: str, user_id: int,
                 technical_question_count: int = TECHNICAL_MAIN_QUESTION_COUNT, starter_questions: Optional[list[dict]] = None,
                 portfolio_question_number: int | None = None, assessment_plans=None,
                 evidence_context: str = "", evidence_schema: str = "",
                 posting_topics: Optional[list[dict]] = None):
        _build_regular_slots(technical_question_count, portfolio_question_number)
        self.technical_question_count=technical_question_count
        self.portfolio_question_number=portfolio_question_number
        self.starter_questions=starter_questions or []
        expected_count = 1 if portfolio_question_number is not None else technical_question_count
        if portfolio_question_number is not None and not self.starter_questions:
            raise ValueError("A portfolio slot requires a selected starter question.")
        if self.starter_questions and len(self.starter_questions)!=expected_count:
            raise ValueError("Starter selection and technical question count must match.")
        self.db = db
        self.job = job
        self.essays = essays
        self.role = role
        self.name = name
        self.session_id = session_id
        self.user_id = user_id
        self.assessment_plans = dict(assessment_plans or {})
        self.posting_topics = {t["question_number"]: t for t in posting_topics or []}
        self.evidence_context = evidence_context
        self.evidence_schema = evidence_schema
        self.evidence_observations = None

    def _create_new_session(self) -> int:
        new_session = InterviewSession(user_id=self.user_id)
        self.db.add(new_session)
        self.db.commit()
        self.db.refresh(new_session)
        self.session_id = new_session.id
        return self.session_id

    async def manager(
        self,
        interview_history: list[InterviewHistoryEntry],
        state: int | str | None = None,
        last_question_code: Optional[str] = None,
        asked_questions: str = "",
    ) -> InterviewResponse:
        if self.session_id is None:
            await self._run_sync_task(self._create_new_session)

        last_interview = interview_history[-1] if interview_history else None
        history_str = self._format_history(interview_history)
        asked_questions = asked_questions or self._format_asked_questions_from_history(interview_history)

        if last_question_code is not None:
            question_code, final_question = await self.generate_next_question(
                last_question_code,
                last_interview,
                history_str,
                asked_questions,
            )
        else:
            current_code = question_code_for_state(0 if state is None else state, self.technical_question_count,
                self.portfolio_question_number)
            final_question = await self.generate_question_by_code(
                current_code,
                last_interview,
                history_str,
                asked_questions,
            )
            question_code = current_code

        next_code = next_regular_question_code(question_code,self.technical_question_count,self.portfolio_question_number)
        return InterviewResponse(
            result=final_question,
            state=legacy_state_for_code(next_code),
            session_id=self.session_id,
            question_code=question_code,
            next_question_code=next_code,
        )

    async def generate_next_question(
        self,
        last_question_code: Optional[str],
        last_interview,
        interview_history: str = "",
        asked_questions: str = "",
    ) -> tuple[str, str]:
        previous_question, previous_answer = self._last_interview_parts(last_interview)
        history_str = interview_history or self._format_last_interview(previous_question, previous_answer)

        if _can_retry_culture_answer(last_question_code):
            retry_code = _culture_retry_code(REGULAR_SLOT_BY_CODE[last_question_code].question_number)
            retry_slot = _slot_for_code(retry_code)
            plan = await self._plan_question(
                retry_slot,
                previous_question,
                previous_answer,
                history_str,
                asked_questions,
            )
            if self._as_bool(self._response_text(plan, "should_retry")):
                question = await self._generate_retry_question(
                    retry_slot,
                    plan,
                    previous_question,
                    previous_answer,
                    asked_questions,
                )
                return retry_code, question

        next_code = next_regular_question_code(last_question_code,self.technical_question_count,self.portfolio_question_number)
        question = await self.generate_question_by_code(
            next_code,
            last_interview,
            history_str,
            asked_questions,
        )
        return next_code, question

    async def generate_question_by_state(
        self,
        state: int | str,
        history_str: str,
        asked_questions: str = "",
    ) -> str:
        return await self.generate_question_by_code(
            question_code_for_state(state,self.technical_question_count,self.portfolio_question_number),
            None,
            history_str,
            asked_questions,
        )

    async def generate_question_by_code(
        self,
        question_code: str,
        last_interview=None,
        interview_history: str = "",
        asked_questions: str = "",
    ) -> str:
        if question_code == END_QUESTION_CODE:
            return "모든 인터뷰가 종료되었습니다. 수고하셨습니다."

        slot = _slot_for_code(question_code,self.technical_question_count,self.portfolio_question_number)
        starter=self._starter_for_slot(slot)
        if slot.slot_type=="technical_main" and starter:
            self.assessment_plans[slot.code] = self._assessment_plan(slot)
            return f"{self._opening(slot)} {starter['question']}".strip()
        previous_question, previous_answer = self._last_interview_parts(last_interview)
        plan = await self._plan_question(
            slot,
            previous_question,
            previous_answer,
            interview_history,
            asked_questions,
        )

        if slot.phase == "technical":
            question = await self._generate_technical_question(
                slot,
                plan,
                interview_history,
                asked_questions,
            )
            return f"{self._opening(slot)} {question}".strip()

        if slot.slot_type == "culture_retry":
            return await self._generate_retry_question(
                slot,
                plan,
                previous_question,
                previous_answer,
                asked_questions,
            )

        question = await self._generate_culture_question(
            slot,
            plan,
            interview_history,
            asked_questions,
        )
        return f"{self._opening(slot)} {question}".strip()

    async def _plan_question(
        self,
        slot: QuestionSlot,
        previous_question: str,
        previous_answer: str,
        interview_history: str,
        asked_questions: str,
    ):
        planner = dspy.ChainOfThought(InterviewPlannerSignature)
        result = await asyncio.wait_for(
            self._run_lm_task(
                _planner_lm_context,
                planner,
                role=self.role or self.job,
                essays=self.essays or "",
                current_question_code=slot.code,
                slot_type=slot.slot_type,
                previous_question=previous_question,
                previous_answer=previous_answer,
                asked_questions=asked_questions,
                interview_history=interview_history,
                schwartz_groups=SCHWARTZ_GROUPS,
                portfolio_context=self._portfolio_context(slot),
                starter_question=(self._starter_for_slot(slot) or {}).get("question",""),
                starter_purpose=(self._starter_for_slot(slot) or {}).get("purpose",""),
                assessment_plan=json.dumps(self._assessment_plan(slot), ensure_ascii=False) if slot.phase == "technical" else "",
                evidence_context=self.evidence_context,
                evidence_schema=self.evidence_schema,
            ),
            timeout=30.0,
        )
        if slot.phase == "technical":
            self.assessment_plans[slot.code] = self._assessment_plan(slot, result)
        self.evidence_observations = getattr(result, "evidence_observations", None)
        return result

    def _assessment_plan(self, slot, result=None):
        starter = self._starter_for_slot(slot)
        root = self.assessment_plans.get(f"S_{slot.question_number:02d}_00") or {}
        posting = None
        if slot.phase == "technical" and slot.question_number != self.portfolio_question_number:
            posting = self.posting_topics.get(slot.question_number)
        intent = self._response_text(result, "question_intent") if result is not None else ""
        if posting and posting.get("mode") == "PROBE":
            intent = f"{POSTING_PROBE_INTENT} {intent}" if intent else POSTING_PROBE_INTENT
        plan = assessment_plan(slot.code, portfolio=bool(starter),
            topic=root.get("topic") or (posting or {}).get("text") or (starter or {}).get("project_title", "")
                or (self._response_text(result, "focus_topic") if result is not None else ""),
            intent=intent)
        if plan is not None and posting:
            plan["posting_requirement"] = {"requirement_id": posting.get("requirement_id"), "mode": posting.get("mode")}
        return plan

    async def _generate_technical_question(
        self,
        slot: QuestionSlot,
        plan,
        interview_history: str,
        asked_questions: str,
    ) -> str:
        generator = dspy.ChainOfThought(TechnicalQuestionGeneratorSignature)
        response = await asyncio.wait_for(
            self._run_lm_task(
                use_fast_lm,
                generator,
                role=self.role or self.job,
                essays=self.essays or "",
                current_question_code=slot.code,
                slot_type=slot.slot_type,
                asked_questions=asked_questions,
                interview_history=interview_history,
                focus_topic=(self.assessment_plans.get(slot.code) or {}).get("topic") or self._response_text(plan, "focus_topic"),
                question_intent=self._response_text(plan, "question_intent"),
                assessment_plan=json.dumps(self.assessment_plans.get(slot.code) or self._assessment_plan(slot), ensure_ascii=False),
                portfolio_context=self._portfolio_context(slot),
                starter_question=(self._starter_for_slot(slot) or {}).get("question",""),
                starter_purpose=(self._starter_for_slot(slot) or {}).get("purpose",""),
            ),
            timeout=30.0,
        )
        return self._clean_question(response.question)

    def _starter_for_slot(self,slot):
        if self.portfolio_question_number is not None:
            return self.starter_questions[0] if slot.phase == "technical" and slot.question_number == self.portfolio_question_number else None
        index=slot.question_number-1
        return self.starter_questions[index] if slot.phase=="technical" and 0<=index<len(self.starter_questions) else None

    def _portfolio_context(self,slot):
        starter=self._starter_for_slot(slot)
        if not starter:return ""
        from modules.portfolio_context import ensure_context_budget
        text=json.dumps({"group_id":starter.get("group_id",starter.get("project_id")),"project_title":starter["project_title"],
                         "source_pages":starter.get("source_pages",[]),"warning_pages":starter["warning_pages"],
                         "selection_reason":starter.get("selection_reason",{}),
                         "project_text":starter["project_text"]},ensure_ascii=False)
        ensure_context_budget(text)
        return text

    async def _generate_culture_question(
        self,
        slot: QuestionSlot,
        plan,
        interview_history: str,
        asked_questions: str,
    ) -> str:
        generator = dspy.ChainOfThought(CultureQuestionGeneratorSignature)
        response = await asyncio.wait_for(
            self._run_lm_task(
                use_fast_lm,
                generator,
                role=self.role or self.job,
                essays=self.essays or "",
                current_question_code=slot.code,
                asked_questions=asked_questions,
                interview_history=interview_history,
                schwartz_groups=SCHWARTZ_GROUPS,
                schwartz_group=self._response_text(plan, "schwartz_group"),
                schwartz_values=self._response_text(plan, "schwartz_values"),
                culture_type=self._response_text(plan, "culture_type"),
                question_intent=self._response_text(plan, "question_intent"),
            ),
            timeout=30.0,
        )
        return self._clean_question(response.question)

    async def _generate_retry_question(
        self,
        slot: QuestionSlot,
        plan,
        previous_question: str,
        previous_answer: str,
        asked_questions: str,
    ) -> str:
        generator = dspy.ChainOfThought(RetryQuestionGeneratorSignature)
        response = await asyncio.wait_for(
            self._run_lm_task(
                use_fast_lm,
                generator,
                role=self.role or self.job,
                previous_question=previous_question,
                previous_answer=previous_answer,
                asked_questions=asked_questions,
                retry_reason=self._response_text(plan, "retry_reason"),
                schwartz_group=self._response_text(plan, "schwartz_group"),
                schwartz_values=self._response_text(plan, "schwartz_values"),
                question_intent=self._response_text(plan, "question_intent"),
            ),
            timeout=30.0,
        )
        return self._clean_question(response.question)

    def _opening(self, slot: QuestionSlot) -> str:
        if slot.code == REGULAR_SLOTS[0].code:
            return f"{self.name}님 안녕하세요. 기술 면접을 시작하겠습니다."
        if slot.slot_type == "technical_main":
            if slot.question_number == self.portfolio_question_number:
                return "이제 포트폴리오에 기재된 프로젝트 경험을 여쭤보겠습니다."
            return "좋습니다. 다음 기술 주제로 넘어가겠습니다."
        if slot.code == _culture_code(1):
            return f"{self.name}님, 이제 인성/적성 면접을 시작하겠습니다."
        if slot.slot_type == "culture_main":
            return "다음 인성/적성 질문으로 넘어가겠습니다."
        return ""

    def _format_history(self, interview_history) -> str:
        history = []
        for entry in interview_history or []:
            history.append(f"Q: {entry.question}")
            history.append(f"A: {entry.answer}")
        return "\n".join(history)

    def _format_asked_questions_from_history(self, interview_history) -> str:
        questions = []
        for index, entry in enumerate(interview_history or [], start=1):
            question = str(getattr(entry, "question", "") or "").strip()
            if question:
                questions.append(f"{index}. {question}")
        return "\n".join(questions)

    def _last_interview_parts(self, last_interview) -> tuple[str, str]:
        if last_interview is None:
            return "", ""
        return (
            str(getattr(last_interview, "question", "") or ""),
            str(getattr(last_interview, "answer", "") or ""),
        )

    def _format_last_interview(self, question: str, answer: str) -> str:
        parts = []
        if question:
            parts.append(f"Q: {question}")
        if answer:
            parts.append(f"A: {answer}")
        return "\n".join(parts)

    def _response_text(self, response, field_name: str) -> str:
        return str(getattr(response, field_name, "") or "").strip()

    def _as_bool(self, value) -> bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"true", "1", "yes", "y", "네", "예", "맞음"}

    def _clean_question(self, question: str) -> str:
        cleaned = (question or "").strip()
        if not cleaned:
            raise RuntimeError("LLM returned an empty interview question.")
        return cleaned

    async def _run_sync_task(self, func, *args, **kwargs):
        return await asyncio.to_thread(func, *args, **kwargs)

    async def _run_lm_task(self, lm_context, func, *args, **kwargs):
        from modules.portfolio_context import ensure_context_budget
        ensure_context_budget(*(v for v in kwargs.values() if isinstance(v,str)))
        def run():
            try:
                with lm_context():
                    return func(*args, **kwargs)
            except Exception:
                raise RuntimeError("Interview model call failed.") from None

        return await asyncio.to_thread(run)
