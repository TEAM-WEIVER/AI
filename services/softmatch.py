from sqlalchemy.orm import Session
import numpy as np
import json
import asyncio

from models.debug_sehemas import UserProfile,MatchResponse
from models.extract import ExtractionResult
from models.database import UserEmbedding, InterviewRecord
from models.evaluation import EvaluationTask
from modules.evaluation import EvalModule
from modules.embedding import Embedding
from modules.search import SoftMatch
from modules.hardfilter import HardFilter
from services.notification_service import NotificationService

# 대표 벡터 생성
def make_RV(db: Session, user_id: int) -> np.ndarray:
    CATEGORY_WEIGHTS = {
        "experience": 0.4,
        "skill": 0.4,
        "certification": 0.2,
    }

    user_embeddings = db.query(UserEmbedding).filter(UserEmbedding.user_id == user_id).all()
    if not user_embeddings:
        return None
    
    weighted_vectors = []
    total_weight = 0.0

    for emb in user_embeddings:
        weight = CATEGORY_WEIGHTS.get(emb.category)
        weighted_vectors.append(emb.embedding * weight)
        total_weight += weight

    representative_vector = np.sum(weighted_vectors, axis=0) / total_weight

    norm = np.linalg.norm(representative_vector)
    if norm > 0:
        representative_vector = representative_vector / norm
    print(representative_vector)
    return representative_vector

def insert_technical(db: Session, user_id: int,user_name: str,embeddings, technical_skills: list[str]):
    embeddings_list = []
    for emb, text in zip(embeddings,technical_skills):
        db_embedding = UserEmbedding(
            user_id=user_id,
            user_name=user_name,
            original_text=text,
            embedding=emb.tolist(),
            category="skill"
        )
        embeddings_list.append(db_embedding)

    db.add_all(embeddings_list)
    db.commit()
    db.refresh(db_embedding)
    return db_embedding

def insert_user_resume(result: ExtractionResult, user_id: int, user_name: str, db: Session):
    embeddings, categories, texts = Embedding.resume_embedding(result)
    embeddings_list = []
    for emb, cat, text in zip(embeddings, categories, texts):
        db_embedding = UserEmbedding(
            user_id=user_id,
            user_name=user_name,
            original_text=text,
            embedding=emb.tolist(),
            category=cat
        )
        embeddings_list.append(db_embedding)

    db.add_all(embeddings_list)
    db.commit()
    db.refresh(db_embedding)
    return True

def match(req:UserProfile, db: Session)->MatchResponse:
    RV = make_RV(db, req.user_id)

    if RV is None:
        return 404

    SM = SoftMatch(user_id=req.user_id, RV=RV, db=db)
    results = SM.run()
    HF = HardFilter(results, req.education, req.experiences, req.certifications, db)
    final_results = HF.run()
    return final_results
