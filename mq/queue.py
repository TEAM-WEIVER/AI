import os

RABBITMQ_URL = os.getenv("RABBITMQ_URL")

EXCHANGE_NAME = "domain.events"
DLX_NAME = "domain.events.dlx"

AI_QUEUE_NAME = "ai.domain.events.queue"
AI_DLQ_NAME = "ai.domain.events.dlq"

# 라우팅 키 모음 (Consumer 바인딩용)
BINDING_KEYS = [
    "#.requested",
    "applicant.profile.changed",
    "interview.transcript.save.requested"
]