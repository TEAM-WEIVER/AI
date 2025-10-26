import dspy

from models.extract import ExtractionResult, ExtractionCultureResult

class extractSignature(dspy.Signature):
  instruction:str = dspy.InputField(
    desc="지원자의 자기소개서에서 추출할 정보에 대한 지침 (한국어)",
    default="자기소개서에서 지원자의 경력, 기술, 자격증 정보를 추출하여 JSON 형식으로 출력하세요."
  )
  essay:str = dspy.InputField(desc="지원자의 자기소개서 텍스트 (한국어)")
  result:ExtractionResult = dspy.OutputField(desc="지원자의 직무, 경력, 기술, 자격증 정보")

class extractCultureSignature(dspy.Signature):
  """지원자 응답에서 Schwartz의 10가지 가치 차원 점수를 추출합니다."""
  question:str = dspy.InputField(desc="인터뷰 질문 (한국어)")
  answer:str = dspy.InputField(desc="지원자의 응답 텍스트 (한국어)")
  values: ExtractionCultureResult = dspy.OutputField(desc="가치 차원별 점수 (0~1 사이의 실수)")

class extractSkillSignature(dspy.Signature):
  """
  지원자의 응답에서 지원자가 사용한 기술 스택들을 추출합니다.
  추출한 기술 스택들을 바탕으로 후에 기술면접을 진행할 예정입니다.
  """
  question:str = dspy.InputField(desc="인터뷰 질문 (한국어)")
  answer:str = dspy.InputField(desc="지원자의 응답 텍스트 (한국어)")
  skill:list[str] = dspy.OutputField(desc="인터뷰에서 지원자가 사용한 기술 스택들")