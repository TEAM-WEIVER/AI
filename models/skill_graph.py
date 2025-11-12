IT_SKILL_GRAPH = {
    # 별칭/동의어: "입력 키워드" -> "표준 스킬명" 매핑
    "aliases": {
        "pytorch": "PyTorch",
        "파이토치": "PyTorch",
        "aws s3": "Amazon S3",
        "s3": "Amazon S3",
        "aws": "AWS",
        "아마존웹서비스": "AWS",
        "msa": "Microservice Architecture",
        "spring boot": "Spring Boot",
        "스프링부트": "Spring Boot",
        "java": "Java",
        "딥러닝": "Deep Learning",
        "머신러닝": "Machine Learning",
        "ml": "Machine Learning"
    },
    
    "relations": {
        "PyTorch": {
            "canonical_name": "PyTorch",
            "tags": ["Deep Learning", "Machine Learning", "Python Framework"]
        },
        "Amazon S3": {
            "canonical_name": "Amazon S3",
            "tags": ["AWS", "Cloud Storage", "Cloud"]
        },
        "AWS": {
            "canonical_name": "AWS",
            "tags": ["Cloud", "Amazon Web Services"]
        },
        "Microservice Architecture": {
            "canonical_name": "Microservice Architecture",
            "tags": ["Backend Architecture", "System Design"]
        },
        "Spring Boot": {
            "canonical_name": "Spring Boot",
            "tags": ["Java Framework", "Backend Framework", "Java"]
        },
        "Java": {
            "canonical_name": "Java",
            "tags": ["Backend"]
        },
        "Deep Learning": {
            "canonical_name": "Deep Learning",
            "tags": ["Machine Learning", "AI"]
        },
        "Machine Learning": {
            "canonical_name": "Machine Learning",
            "tags": ["AI", "Data Science"]
        }
    }
}