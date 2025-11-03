import dspy

class hardFilterSignature(dspy.Signature):
  """
  기업 JD의 필수 조건과 지원자 정보를 비교하여, 
  지원자가 모든 필수 조건을 충족하는지 판단합니다.
  
  판단 기준:
  - JD에 명시된 필수 조건(경력, 학력, 기술, 자격증 등)을 모두 만족해야 True로 간주합니다.
  - JD에 명시된 전공과 정확히 일치하지 않더라도 관련된 학문이라면 관련 전공으로 폭넓게 인정합니다.
  - 일부만 충족하거나 불명확한 경우 False로 판단합니다.
  """

  # JD (기업 측 정보)
  requirements: str = dspy.InputField(
    desc="기업의 필수 자격 요건이 담긴 텍스트"
  )

  # 지원자 정보 (LLM이 명확히 비교할 수 있도록 구분)
  education: str = dspy.InputField(desc="지원자의 학력 정보")
  experiences: str = dspy.InputField(desc="지원자의 경력 정보")
  certifications: str = dspy.InputField(desc="지원자의 자격증 목록")

  # 출력
  is_match: bool = dspy.OutputField(
    desc="기업의 필수 조건을 모두 만족하면 True, 일부 불충족 시 False"
  )
  reason: str = dspy.OutputField(
    desc="판단 근거 또는 부족한 조건에 대한 설명"
  )