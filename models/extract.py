from typing import List, Optional
from pydantic import BaseModel, Field

class Experience(BaseModel):
    company: Optional[str]
    duration: Optional[str]
    role: Optional[str]

class ExtractionResult(BaseModel):
    role: str = Field(..., description="지원자의 직무 (예: 백엔드 개발자, 데이터 분석가 등)")
    experiences: List[Experience] = Field(..., description="지원자의 경력 정보 리스트")
    technical_skills: List[str] = Field(..., description="지원자의 기술 스택 리스트")
    certifications: List[str] = Field(..., description="지원자의 자격증 리스트")

class ExtractionCultureResult(BaseModel):
    자기방향: float = Field(..., description="자율성, 창의성, 독립적 사고를 중시하는 정도 (0~1)")
    자극: float = Field(..., description="새로운 경험, 도전, 모험을 추구하는 정도 (0~1)")
    쾌락: float = Field(..., description="즐거움, 쾌감, 만족을 추구하는 정도 (0~1)")
    성취: float = Field(..., description="성공, 유능함, 성과를 중시하는 정도 (0~1)")
    권력: float = Field(..., description="지배력, 사회적 지위, 영향력의 중요도 (0~1)")
    안전: float = Field(..., description="안정, 질서, 사회적 조화의 중요도 (0~1)")
    순응: float = Field(..., description="규칙 준수, 질서 유지, 복종의 중요도 (0~1)")
    전통: float = Field(..., description="문화적/가족적 전통 존중의 정도 (0~1)")
    호의: float = Field(..., description="타인 복지, 충성, 배려의 중요도 (0~1)")
    보편주의: float = Field(..., description="평등, 환경, 사회 정의의 중요도 (0~1)")
