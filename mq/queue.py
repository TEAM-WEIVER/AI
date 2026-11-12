import os

RABBITMQ_URL = os.getenv("RABBITMQ_URL")

EXCHANGE_NAME = "domain.events"
DLX_NAME = "domain.events.dlx"

AI_QUEUE_NAME = "ai.domain.events.queue"
AI_DLQ_NAME = "ai.domain.events.dlq"

# 라우팅 키 모음 (Consumer 바인딩용)
BINDING_KEYS = [
    "#.requested",
    "interview.transcript.save.requested"
]


async def configure_consumer_bindings(queue, exchange):
    # Durable bindings survive worker restarts; remove the retired profile flow.
    await queue.unbind(exchange, routing_key="applicant.profile.changed")
    for key in BINDING_KEYS:
        await queue.bind(exchange, routing_key=key)
