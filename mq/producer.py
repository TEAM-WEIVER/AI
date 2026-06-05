# mq/producer.py
import json
import aio_pika
from pydantic import BaseModel

from mq.queue import EXCHANGE_NAME

async def publish_event(channel: aio_pika.abc.AbstractChannel, event_model: BaseModel, routing_key: str):
    """
    Pydantic 모델을 JSON으로 직렬화하여 RabbitMQ로 발행합니다.
    """
    exchange = await channel.get_exchange(EXCHANGE_NAME)
    
    # Pydantic 모델 -> JSON Bytes
    message_body = event_model.model_dump_json().encode("utf-8")
    
    message = aio_pika.Message(
        body=message_body,
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT # 메시지 영속성 보장
    )
    
    # 발행 및 Broker Confirm 대기
    await exchange.publish(message, routing_key=routing_key)
    print(f"[Producer] Published event: {event_model.event_type} to {routing_key}")