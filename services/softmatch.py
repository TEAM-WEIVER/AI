from sqlalchemy.orm import Session
import numpy as np

from models.debug_sehemas import UserProfile,MatchResponse
from models.extract import ExtractionResult
from models.database import UserEmbedding
from modules.embedding import Embedding
from modules.search import SoftMatch
from modules.hardfilter import HardFilter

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
        if weight is None:
            continue
        weighted_vectors.append(np.array(emb.embedding, dtype=np.float32) * weight)
        total_weight += weight

    if total_weight == 0.0:
        return None

    representative_vector = np.sum(weighted_vectors, axis=0) / total_weight

    norm = np.linalg.norm(representative_vector)
    if norm > 0:
        representative_vector = representative_vector / norm
    print(representative_vector)
    return representative_vector

# 사용자 기술 스킬 임베딩 저장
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

# 사용자 이력서 임베딩 저장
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

# 소프트매치 및 하드필터링 통합 매칭 서비스
def match(req:UserProfile, db: Session)->MatchResponse:
    RV = make_RV(db, req.user_id)

    if RV is None:
        return 404

    SM = SoftMatch(user_id=req.user_id, RV=RV, db=db)
    results = SM.run()
    HF = HardFilter(results, "", db)
    final_results = HF.run()
    return final_results
