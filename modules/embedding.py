from sentence_transformers import SentenceTransformer
import numpy as np

from models.extract import ExtractionResult, ExtractionCultureResult

data = {
    "experiences": [
        {
            "company": "삼성전자",
            "duration": "3년",
            "role": "백엔드 개발자"
        }
    ],
    "technical_skills": [
        "Java",
        "Spring",
        "Docker",
        "Kubernetes"
    ],
    "certifications": [
        "정보처리기사",
        "AWS 자격증"
    ]
}

class Embedding:
    # 텍스트로 풀어서 리스트 생성
    model = SentenceTransformer("sentence-transformers/all-mpnet-base-v2",device='cpu')

    @staticmethod
    def resume_embedding(data: ExtractionResult):
        texts = []
        categories = []

        # 경험
        for exp in data.experiences:
            text = f"{exp.company}에서 {exp.duration} 동안 {exp.role}로 근무"
            texts.append(text)
            categories.append("experience")

        # # 기술 스킬
        # for skill in data.technical_skills:
        #     texts.append(skill)
        #     categories.append("skill")

        # 자격증
        for cert in data.certifications:
            texts.append(cert)
            categories.append("certification")

        embeddings = Embedding.model.encode(texts, convert_to_numpy=True)
        return embeddings, categories, texts
    
    @staticmethod
    def JD_embedding(job_description: str, requirements: str, preferential_treatment: str):

        job_embedding = Embedding.model.encode(job_description, convert_to_numpy=True) * 0.5
        req_embedding = Embedding.model.encode(requirements, convert_to_numpy=True) * 0.1
        pref_embedding = Embedding.model.encode(preferential_treatment, convert_to_numpy=True) * 0.4
        embedding = (job_embedding + req_embedding + pref_embedding)
        return embedding
    
    @staticmethod
    def schwartz_embedding(schwartz_framework: ExtractionCultureResult):
        vector = np.array([
            schwartz_framework.자기방향,
            schwartz_framework.자극,
            schwartz_framework.쾌락,
            schwartz_framework.성취,
            schwartz_framework.권력,
            schwartz_framework.안전,
            schwartz_framework.순응,
            schwartz_framework.전통,
            schwartz_framework.호의,
            schwartz_framework.보편주의
        ])
        vector = vector / np.linalg.norm(vector)

        return vector
    
    @staticmethod
    def user_tech_embedding(technical_skills: list[str]):
        embeddings = Embedding.model.encode(technical_skills, convert_to_numpy=True)
        return embeddings