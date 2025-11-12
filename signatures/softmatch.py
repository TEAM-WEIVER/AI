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

class extractSkillKeywordSignature(dspy.Signature):
  """
  ### ROLE ###
  You are an expert HR Technical Recruiter AI. Your **sole task** is to parse a candidate's text and extract **only specific, "hard" skill stacks (technologies, tools, languages, frameworks, platforms).**

  ### DEFINITIONS (CRUCIAL!) ###
  **Extract (ONLY THESE):** 구체적인, 이름이 있는 기술 스택.
    * **Programming Languages:** (e.g., Python, Java, JavaScript, C++)
    * **Frameworks/Libraries:** (e.g., React, Spring Boot, PyTorch, Pandas)
    * **Software/Tools:** (e.g., Docker, Kubernetes, Jira, Figma, Jenkins, Git, Selenium)
    * **Platforms/Services:** (e.g., AWS, GCP, Azure, Vercel, EC2, S3)

  **IGNORE (DO NOT EXTRACT):**
    * **General Concepts/Competencies:** (e.g., "모듈 재설계", "오픈 소스", "최적화", "데이터 분석", "AI", "시스템 설계", "테스트 자동화", "Test Automation")
    * **Soft Skills:** (e.g., "커뮤니케이션", "리더십", "문제 해결", "자기주도 학습", "자기주도", "Self-Direction")
    * **Aspirational/Passive Skills:** (e.g., "React를 배우고 싶습니다", "SQL에 관심 있음", "수업에서 들어봄")
    * **Processes:** (e.g., "Agile", "Scrum")
  ---
  ### EXAMPLES (Few-shot) ###

  [Example 1]
  question: "주로 어떤 기술을 사용해 모델을 개발하셨나요?"
  answer: "저는 Pytorch를 사용해 3년간 모델을 개발했으며, AWS S3를 활용했습니다. 팀원이 사용하던 React는 배워보고 싶습니다."
  skill: ["Pytorch", "AWS S3"]

  [Example 2]
  question: "보유하신 주력 기술 스택이 무엇인가요?"
  answer: "SQL에 관심이 많습니다. 주력 기술은 Java와 Spring Boot이며, 2개의 상용 프로젝트를 완료했습니다. MSA 구조에 대한 이해가 있습니다."
  skill: ["Java", "Spring Boot", "MSA"]

  [Example 3]
  question: "Python 경험이 있나요?"
  answer: "아니요, 하지만 C++은 자신 있습니다."
  skill: ["C++"]

  [Example 4]
  question: "디자인 및 배포 경험에 대해 말씀해주세요."
  answer: "주로 Figma로 디자인했고, 프론트엔드는 Vercel에 배포했습니다. Docker는 사용해 본 적이 없습니다."
  skill: ["Figma", "Vercel"]

  [Example 5]
  question: "본인의 강점이 무엇이라고 생각하시나요?"
  answer: "저는 자기주도(Self-Direction) 학습 능력이 뛰어나며, 테스트 자동화(Test Automation) 경험을 쌓았습니다. 주력 툴은 Selenium입니다."
  skill: ["Selenium"]
  """
  question:str = dspy.InputField(desc="인터뷰 질문 (한국어)")
  answer:str = dspy.InputField(desc="지원자의 응답 텍스트 (한국어)")
  skill:list[str] = dspy.OutputField(desc="The value should be an array of the extracted skill strings. If no positive skills are found, return an empty array.")