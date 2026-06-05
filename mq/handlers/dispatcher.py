import asyncio
from mq.producer import publish_event
import uuid
from datetime import datetime
from sqlalchemy.orm import Session

from models.event_queue import EventParser ,InterviewQuestionGeneratedEvent, InterviewQuestionGeneratedData



async def dispatch_event(raw_body: bytes, db: Session, channel):
    """
    1. 메시지 파싱 (Phase 2)
    2. 이벤트 타입별 핸들러로 분기
    """
    # 1. Pydantic을 통한 검증 (필수값 누락/타입 오류 시 여기서 에러 발생 -> DLQ로 직행)
    event = EventParser.validate_json(raw_body)
    
    # 2. 이벤트 분기
    match event.event_type:
        case "INTERVIEW_QUESTION_REQUESTED":
            await handle_interview_question(event, db, channel)
            
        case "APPLICANT_PROFILE_CHANGED":
            # await handle_profile_sync(event, db, channel)
            pass
            
        case _:
            print(f"[Dispatcher] Unhandled event type: {event.event_type}")

async def handle_interview_question(request_event: InterviewQuestionRequestedEvent, db: Session, channel):
    """
    면접 질문 생성 요청 처리 핸들러
    """
    data = request_event.data
    
    # 1. DB 멱등성 검증 (Phase 3의 Insert-On-Conflict 활용)
    # AI 추론 전에 DB에 저장부터 시도하여 중복을 막습니다.
    is_duplicate = await save_interview_question_idempotent(
        db=db,
        session_id=data.interview_session_id,
        seq=data.sequence,
        code=data.last_question_code or "START",
        text="pending" # 임시 상태 저장
    )
    
    if is_duplicate:
        # 이미 DB에 (session_id, sequence)가 존재함 -> 중복 수신
        print(f"[Idempotency] Duplicate question request (Seq: {data.sequence}). Skipping AI logic.")
        return # 그대로 함수를 종료하면 Consumer에서 ack 처리함 (MVP 정책)

    # 2. 처음 수신한 메시지라면 AI 로직 수행 (ex: vLLM 호출 등)
    # 실제 환경에서는 모델 추론 코드가 들어갑니다.
    print(f"[AI Task] Generating question for session {data.interview_session_id}...")
    await asyncio.sleep(2) # AI 추론 시뮬레이션
    generated_question = "새로운 아이디어로 변화를 시도했던 경험을 말씀해주세요."
    next_code = "C_01_00"

    # 3. DB 최종 상태 업데이트 (임시 저장했던 text 업데이트)
    # (업데이트 쿼리 로직 호출 생략)

    # 4. 결과 이벤트 생성 (correlation_id 매핑)
    
    response_event = InterviewQuestionGeneratedEvent(
        event_id=f"RES-{uuid.uuid4()}",
        event_type="INTERVIEW_QUESTION_GENERATED",
        correlation_id=request_event.event_id, # 요청 ID를 correlation_id에 삽입!
        occurred_at=datetime.utcnow(),
        data=InterviewQuestionGeneratedData(
            applicant_id=data.applicant_id,
            interview_session_id=data.interview_session_id,
            next_question_code=next_code,
            sequence=data.sequence,
            question=generated_question
        )
    )
    
    # 5. RabbitMQ로 발행
    await publish_event(channel, response_event, routing_key="interview.question.generated")