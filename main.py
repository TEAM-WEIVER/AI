import dspy
import os
from fastapi import FastAPI

from api.softmatch import router as softmatch_router 

# Anthropic
claude = dspy.LM("claude-3-haiku-20240307", api_key="YOUR_ANTHROPIC_API_KEY")
# OpenAI
gpt = dspy.LM("openai/gpt-4o-mini", api_key=os.getenv("OPENAI_API_KEY"))

dspy.configure(lm=gpt)

app = FastAPI()
app.include_router(softmatch_router)