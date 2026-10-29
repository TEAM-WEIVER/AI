"""Internal service API; a dedicated server key is required on both routes."""
import json
import os
import secrets
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models.database import ApplicantProfile
from models.portfolio_api import QuestionPoolResponse, SelectPortfolioQuestionsRequest, SelectedPortfolioQuestionsResponse
from services.portfolio import PortfolioSelectionError, question_pool, select_questions

def require_worker_key(x_worker_key:str | None=Header(default=None)):
    expected=os.getenv("PORTFOLIO_WORKER_API_KEY")
    if not expected:raise HTTPException(503,"Portfolio worker API is not configured.")
    if not x_worker_key or not secrets.compare_digest(x_worker_key.encode("utf-8"),expected.encode("utf-8")):
        raise HTTPException(401,"Worker authentication required.")


router=APIRouter(prefix="/worker/portfolio",tags=["포트폴리오 면접 질문"],dependencies=[Depends(require_worker_key)])


@router.get("/{applicant_id}/questions",response_model=QuestionPoolResponse)
def list_questions(applicant_id:int,db:Session=Depends(get_db)):
    try:return question_pool(db,applicant_id)
    except PortfolioSelectionError as error:raise HTTPException(409,str(error)) from None


@router.post("/interviews/select",response_model=SelectedPortfolioQuestionsResponse)
def select_interview_questions(request:SelectPortfolioQuestionsRequest,db:Session=Depends(get_db)):
    profile=db.query(ApplicantProfile).filter(ApplicantProfile.applicant_id==request.applicant_id).one_or_none()
    if profile is None:raise HTTPException(404,"Applicant profile is not ready.")
    essays="\n".join(f"Q: {e.get('question','')}\nA: {e.get('answer','')}" for e in (profile.essays or []))
    if not essays.strip():
        essays=json.dumps({k:getattr(profile,k,[]) for k in ("educations","experiences","certifications")},ensure_ascii=False)
    try:
        context=select_questions(db,request.applicant_id,str(request.interview_session_id),essays,
                                 count=request.count,starter_ids=request.starter_question_ids)
        response={"interview_session_id":context.interview_session_id,"bank_id":context.bank_id,
                  "count":context.technical_question_count,"starter_question_ids":list(context.starter_ids)}
        db.commit()
        return response
    except PortfolioSelectionError as error:
        db.rollback()
        raise HTTPException(409,str(error)) from None
    except Exception:
        db.rollback()
        raise
