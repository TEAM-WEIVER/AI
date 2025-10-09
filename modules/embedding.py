from sentence_transformers import SentenceTransformer

from models.extract import ExtractionResult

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
    model = SentenceTransformer("sentence-transformers/all-mpnet-base-v2")

    @staticmethod
    def resume_embedding(data: ExtractionResult):
        texts = []
        categories = []

        # 경험
        for exp in data.experiences:
            text = f"{exp.company}에서 {exp.duration} 동안 {exp.role}로 근무"
            texts.append(text)
            categories.append("experience")

        # 기술 스킬
        for skill in data.technical_skills:
            texts.append(skill)
            categories.append("skill")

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