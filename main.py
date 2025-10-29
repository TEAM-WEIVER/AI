import dspy
import os
from fastapi import FastAPI, Request
import boto3
import logging

from api.softmatch import router as softmatch_router
from api.debug import router as debug_router
from modules.evaluation import EvalModule
from services.notification_service import NotificationService

# Anthropic
claude = dspy.LM("claude-3-haiku-20240307", api_key="YOUR_ANTHROPIC_API_KEY")
# OpenAI
gpt = dspy.LM("openai/gpt-4o-mini", api_key=os.getenv("OPENAI_API_KEY"))
# Bedrock
bedrock = dspy.LM(
    # haiku 3.5
    model="bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0", 
    # haiku 4.5
    # model="bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0",
    region_name="us-east-1"
)

dspy.configure(lm=bedrock)

app = FastAPI()
app.include_router(softmatch_router)
app.include_router(debug_router)

@app.middleware("http")
async def log_raw_request_body(request: Request, call_next):
    # POST 요청일 경우에만 body를 로깅
    if request.method == "POST":
        body = await request.body()
        
        # body를 로깅 (터미널에 출력)
        # ⚠️ 주의: 실제 프로덕션에서는 민감한 정보가 로그에 남을 수 있으니 디버깅용으로만 사용하세요.
        try:
            logging.info(f"--- Raw Request Body ({request.url.path}) ---")
            logging.info(body.decode())
        except Exception:
            logging.info(f"[Raw Body: Not decodable or empty]")
        logging.info("------------------------------------------")

        # FastAPI가 이 body를 다시 읽을 수 있도록 스트림을 재생성해줘야 함 (필수!)
        async def receive():
            return {"type": "http.request", "body": body}
        
        # 재생성된 body로 새로운 request 객체를 만들어 다음 단계로 전달
        new_request = Request(request.scope, receive)
        response = await call_next(new_request)
        return response
    
    # POST가 아니면 그냥 통과
    response = await call_next(request)
    return response