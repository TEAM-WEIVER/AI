from sqlalchemy.orm import Session
import numpy as np
import json

from models.database import UserEmbedding
from models.evaluation import EvaluationTask
from modules.evaluation import EvalModule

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

async def run_evaluation(task: EvaluationTask):
    # # 0. DB에 먼저 저장 (원래 /api/evaluate에 있던 로직)
    
    # # 1. 답변 평가
    # eval_result EvalModule.forward(task.question,task.answer)
    # eval_result = await evaluate_answer(answer)
    # update_eval(session_id, question, eval_result)

    # # 2. 마지막 질문이라면 종합 분석
    # if is_last:
    #     print(f"[{session_id}] 마지막 평가이므로 종합 분석 시작")
    #     summary = await analyze_final(session_id)
    #     mark_session_done(session_id, summary)

    #     # 3. Spring 서버에 콜백 (인터뷰 종료 알림)
    #     try:
    #         # (실제 운영 시에는 requests 대신 httpx.AsyncClient 사용 권장)
    #         requests.post("http://spring-server/interview/complete", json={
    #             "session_id": session_id,
    #             "state": 500,
    #             "summary": summary
    #         }, timeout=5)
    #         print(f"[{session_id}] Spring 콜백 전송 완료")
    #     except requests.exceptions.RequestException as e:
    #         print(f"[{session_id}] Spring 콜백 전송 실패: {e}")
    pass