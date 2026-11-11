# mq/connection.py
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
import aio_pika
from database import Base, engine, SessionLocal
import models.database  # noqa: F401 - register SQLAlchemy models before create_all
from mq.queue import (
    RABBITMQ_URL, EXCHANGE_NAME, DLX_NAME, 
    AI_QUEUE_NAME, AI_DLQ_NAME, BINDING_KEYS
)
from mq.consumer import process_message

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)

    # 1. 커넥션 및 인프라 선언
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel(publisher_confirms=True)
    await channel.set_qos(prefetch_count=1)

    dlx = await channel.declare_exchange(DLX_NAME, aio_pika.ExchangeType.TOPIC, durable=True)
    dlq = await channel.declare_queue(AI_DLQ_NAME, durable=True)
    # AI 수신 패턴만 바인딩한다. 운영의 기존 '#' 바인딩은 배포 후 별도 제거한다.
    for key in ["#.requested", "applicant.profile.changed"]:
        await dlq.bind(dlx, routing_key=key)

    exchange = await channel.declare_exchange(EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True)
    queue = await channel.declare_queue(
        AI_QUEUE_NAME, durable=True, arguments={"x-dead-letter-exchange": DLX_NAME}
    )
    
    for key in BINDING_KEYS:
        await queue.bind(exchange, routing_key=key)

    app.state.amqp_connection = connection
    app.state.amqp_channel = channel

    print("=== RabbitMQ Connected & Topology Declared ===")
    
    # 2. 백그라운드 Consumer Task 시작
    # process_message를 콜백으로 등록하여 메시지가 큐에 들어올 때마다 실행되게 함
    consumer_task = asyncio.create_task(
        queue.consume(lambda msg: process_message(msg, channel, SessionLocal))
    )
    
    yield # FastAPI 서버 구동

    # 3. 종료 시 자원 회수
    print("=== Shutting down RabbitMQ ===")
    consumer_task.cancel()
    await connection.close()
