from fastapi import FastAPI
import mlflow
from contextlib import asynccontextmanager
import aio_pika

from modules.llm import configure_default_lm
from mq.connection import lifespan
from api.worker import router as softmatch_router
from api.debug import router as debug_router
from api.company import router as company_router
from api.simulate import router as simulate_router
from api.portfolio import router as portfolio_router

configure_default_lm()
mlflow.set_experiment("Hybrid_Matching")

app = FastAPI(lifespan=lifespan)

app.include_router(softmatch_router)
app.include_router(company_router)
app.include_router(simulate_router)
app.include_router(debug_router)
app.include_router(portfolio_router)
