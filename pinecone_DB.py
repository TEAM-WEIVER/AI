import os
import pinecone
from dotenv import load_dotenv
from pinecone import Pinecone, ServerlessSpec
from sentence_transformers import SentenceTransformer

load_dotenv()

# pincone 인덱스 생성
# region
index_name = "user-resume"
pc = Pinecone(api_key=os.getenv("PINECONE_API_KEY"))

if not pc.has_index(index_name):
    pc.create_index(
        name=index_name,
        dimension=768,  # all-mpnet-base-v2 모델의 차원
        metric="cosine", # 코사인 유사도
        spec=ServerlessSpec(
            cloud='aws',
            region='us-east-1'
        )
    )

index = pc.Index(index_name)
# endregion

# 샘플 이력서 데이터 벡터화 및 인서트
# region
# model = SentenceTransformer("sentence-transformers/all-mpnet-base-v2")

# data = {
#     "experiences": [
#         {
#             "company": "삼성전자",
#             "duration": "3년",
#             "role": "백엔드 개발자"
#         }
#     ],
#     "technical_skills": [
#         "Java",
#         "Spring",
#         "Docker",
#         "Kubernetes"
#     ],
#     "certifications": [
#         "정보처리기사",
#         "AWS 자격증"
#     ]
# }

# # 텍스트로 풀어서 리스트 생성
# texts = []

# for exp in data["experiences"]:
#     texts.append(f"{exp['company']}에서 {exp['duration']} 동안 {exp['role']}로 근무")
# texts.extend(data["technical_skills"])
# texts.extend(data["certifications"])
 
# embeddings = model.encode(texts, convert_to_numpy=True)

# # upset할 벡터 리스트 생성
# vectors = []
# user_id = "test_user_123"
# user_name = "홍길동"
# for i, emb in enumerate(embeddings):
#     vectors.append({
#         "id": f"{user_id}_item_{i}",
#         "values": emb.tolist(),   # numpy → list 변환
#         "metadata": {
#             "user_id": user_id,
#             "user_name": user_name,
#             "original_text": texts[i]
#         }
#     })

# index.upsert(vectors=vectors, namespace=user_id)
# endregion

# 벡터 검색 예시
# region
user_id = "test_user_123"

# top_k를 충분히 크게 설정 (예: 1000)
results = index.query(
    vector=[0]*768,       # 임의 벡터, 실제 유사도와 상관없이 namespace 내 모든 벡터 가져오기
    top_k=1000,
    include_metadata=True,
    namespace=user_id
)

# 모든 벡터 출력
for match in results['matches']:
    print(f"ID: {match['id']}, Text: {match['metadata']['original_text']}")
# endregion