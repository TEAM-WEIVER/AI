import json
from fastapi import APIRouter, Body, Depends, BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from collections import defaultdict

router = APIRouter(
    prefix="/company",
    tags=["기업용 API"],
)
