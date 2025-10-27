from sqlalchemy.orm import Session
import numpy as np
import json

from models.database import UserEmbedding, Interview
from models.evaluation import EvaluationTask
from modules.evaluation import EvalModule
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

async def run_evaluation(task: EvaluationTask, eval_service: EvalModule, notification_service: NotificationService, session_id: str, db: Session):
    try:
        # 1. 답변 평가
        eval_result = await eval_service.forward(
            task.question,
            task.answer,
            task.criteria
        )

        # 2-A. DB에 저장할 객체 생성
        db_interview_record = Interview(
            session_id=task.session_id,
            question=task.question,
            answer=task.answer,
            analysis=json.dumps({k: v.dict() for k, v in eval_result.items()})
        )

        def sync_db_operations():
            db.add(db_interview_record)
            db.commit()
            db.refresh(db_interview_record)
    \
        # 2-C. 동기 함수를 별도 스레드에서 비동기로 실행
        await asyncio.to_thread(sync_db_operations)
        
        # 3. 마지막 질문이라면 종합 분석
        if task.state == 3:
            await notification_service.send_spring_callback(task.session_id)
    except Exception as e:
            print(f"[{session_id}] ERROR in background task: {e}")
            db.rollback()