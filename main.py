import dspy
import os
from fastapi import FastAPI
import mlflow
from contextlib import asynccontextmanager
import aio_pika

from mq.connection import lifespan
from api.worker import router as softmatch_router
from api.debug import router as debug_router
from api.company import router as company_router
from api.simulate import router as simulate_router

# Anthropic
claude = dspy.LM("claude-3-haiku-20240307", api_key="ANTHROPIC_API_KEY")
# OpenAI
# gpt = dspy.LM("openai/gpt-5-mini", api_key=os.getenv("OPENAI_API_KEY"))
gpt = dspy.LM("openai/gpt-4o-mini", api_key=os.getenv("OPENAI_API_KEY"))
# Bedrock
bedrock = dspy.LM(
    # haiku 3.5
    model="bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0", 
    # haiku 4.5
    # model="bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0",
    region_name="us-east-1"
)

dspy.configure(lm=gpt)
mlflow.set_experiment("Hybrid_Matching")

app = FastAPI(lifespan=lifespan)

app.include_router(softmatch_router)
app.include_router(company_router)
app.include_router(simulate_router)
app.include_router(debug_router)
