import asyncio
from pydantic import ValidationError
import aio_pika

from sqlalchemy.orm import sessionmaker
from mq.handlers.dispatcher import dispatch_event

MAX_RETRIES = 3

async def process_message(
    message: aio_pika.abc.AbstractIncomingMessage,
    channel: aio_pika.abc.AbstractChannel,
    session_factory: sessionmaker,
):
    # 메시지를 수동으로 ack/nack 처리하기 위한 context manager
    async with message.process(requeue=False, ignore_processed=True):
        retry_count = 0
        
        while retry_count < MAX_RETRIES:
            db = session_factory()
            try:

                await dispatch_event(message.body, db, channel)
                    
                # 처리가 완벽히 끝나면 수동 ack 전송
                await message.ack()
                return # 루프 탈출
                
            except ValidationError:
                db.rollback()
                # [즉시 DLQ 오류] 필수 필드 누락, 파싱 실패 등
                print("[Consumer] Parse Error! Sending to DLQ immediately. error_type=ValidationError")
                await message.reject(requeue=False) # x-dead-letter-exchange 설정에 의해 DLX로 이동
                return
                
            except Exception as e:
                db.rollback()
                # [일시적 오류] DB 장애, 네트워크 지연 등 -> 재시도
                retry_count += 1
                print(f"[Consumer] Transient Error (Attempt {retry_count}/{MAX_RETRIES}): error_type={type(e).__name__}")
                if retry_count >= MAX_RETRIES:
                    print("[Consumer] Max retries reached. Sending to DLQ.")
                    await message.reject(requeue=False) # N회 초과 시 DLQ로 이동
                    return
                await asyncio.sleep(2 ** retry_count) # Exponential Backoff (2초, 4초, 8초 대기)
            finally:
                db.close()
