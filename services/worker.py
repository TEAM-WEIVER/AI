import asyncio
import numpy as np
from sqlalchemy.orm import Session
from langchain_text_splitters import RecursiveCharacterTextSplitter

from models.schemas import InsertInterviewResultRequest, InsertInterviewResultResponse, Essay, InterviewData
from modules.extract import InterviewExtractionModule
from modules.embedding import Embedding

# 1. 스킬핏 임베딩 계산 함수 (CPU Bound -> Thread로 보냄)
def calculate_skill_embedding(experiences: str, essays: list[Essay], skill_interview: InterviewData):
    essays_text = " ".join([f"Q: {essay.question}\nA: {essay.answer}" for essay in essays])
    interview_text = " ".join([f"Q: {turn.question}\nA: {turn.answer}" for turn in skill_interview.turns])
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    master_text = f"{experiences}\n\n{essays_text}\n\n{interview_text}"
    chunks = splitter.split_text(master_text)
    
    chunk_vectors = Embedding.model.encode(chunks) 
    representative_vector = np.mean(chunk_vectors, axis=0)
    return master_text, representative_vector.tolist()

# 2. 컬처핏 분석 및 임베딩 계산 함수 (I/O Bound + CPU Bound)
async def calculate_culture_embedding(culture_interview: InterviewData):
    culture_question = " ".join([turn.question for turn in culture_interview.turns])
    culture_answer = " ".join([turn.answer for turn in culture_interview.turns])
    
    result = await asyncio.to_thread(
        InterviewExtractionModule.culture, 
        question=culture_question, 
        answer=culture_answer
    )

    # Schwartz 임베딩 생성
    embedding = await asyncio.to_thread(Embedding.schwartz_embedding, result)
    
    return culture_answer, embedding.tolist(), result