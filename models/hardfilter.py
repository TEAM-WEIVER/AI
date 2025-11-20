from pydantic import BaseModel, Field

class HardFilteringResult(BaseModel):
    """
    단일 사용자에 대한 평가 결과를 담는 모델
    """
    user_id: int = Field(..., description="사용자의 고유 식별자 (int)")
    score: float = Field(..., description="사용자에게 부여된 점수 (float)")
    reason: str = Field(..., description="점수에 대한 상세 근거 또는 이유 (str)")