import dspy
import os
from fastapi import FastAPI
import boto3

from api.softmatch import router as softmatch_router 

# Anthropic
claude = dspy.LM("claude-3-haiku-20240307", api_key="YOUR_ANTHROPIC_API_KEY")
# OpenAI
gpt = dspy.LM("openai/gpt-4o-mini", api_key=os.getenv("OPENAI_API_KEY"))
# Bedrock
bedrock = dspy.LM(
    model="bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0", 
    region_name="us-east-1"
)

dspy.configure(lm=bedrock)

app = FastAPI()
app.include_router(softmatch_router)