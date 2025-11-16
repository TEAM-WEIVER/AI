from sqlalchemy.orm import Session
import numpy as np
import json
import asyncio

from models.schemas import MatchRequest,MatchResponse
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

async def run_evaluation(task: EvaluationTask, user_id: int, user_name:str, eval_service: EvalModule, notification_service: NotificationService, session_id: str, state: int, db: Session):
    eval_result = {}
    standard_criteria_enums = []
    technical_criterion_found = False

    for criterion in task.criteria:
        if criterion == "technical":
            technical_criterion_found = True
        else:
            standard_criteria_enums.append(criterion)

    try:
        if standard_criteria_enums:
            standard_criteria_strings = [c.value for c in standard_criteria_enums]
            
            standard_results = await eval_service.forward(
                task.question,
                task.answer,
                standard_criteria_strings
            )
            eval_result.update(standard_results)

        if technical_criterion_found:
            result = await eval_service.testTechnical(
                task.role,
                task.question,
                task.answer
            )
            print(result)
            # 기술 스택 임베딩
            if(result["technical"].score >= 2):
                embedding = Embedding.user_tech_embedding(result["skill_stack"])
                insert_technical(db, user_id, user_name, embedding, result["skill_stack"])
            eval_result['technical'] = result["technical"]

        # 2-A. DB에 저장할 객체 생성
        db_interview_record = InterviewRecord(
            session_id=task.session_id,
            question=task.question,
            answer=task.answer,
            analysis=json.dumps({k: v.dict() for k, v in eval_result.items()})
        )

        def sync_db_operations():
            db.add(db_interview_record)
            db.commit()
            db.refresh(db_interview_record)
    
        # 2-C. 동기 함수를 별도 스레드에서 비동기로 실행
        await asyncio.to_thread(sync_db_operations)
        
        # 3. 마지막 질문시 콜백
        if state == 999:
            await notification_service.send_spring_callback(task.session_id,user_id)
    except Exception as e:
        print(f"[{session_id}] ERROR in background task: {e}")
        db.rollback()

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

def match(req:MatchRequest, db: Session)->MatchResponse:
    RV = make_RV(db, req.user_id)

    if RV is None:
        return 404

    SM = SoftMatch(user_id=req.user_id, RV=RV, db=db)
    results = SM.run()
    HF = HardFilter(results, req.education, req.experiences, req.certifications, db)
    final_results = HF.run()
    return final_results
