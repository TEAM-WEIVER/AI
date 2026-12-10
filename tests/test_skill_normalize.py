import unittest

from models.skill_graph import CATEGORIES, IT_SKILL_GRAPH, SKILLS
from modules.normalize import canonical_skill, lookup_skill, normalize, skill_key, skill_keys, split_skill_names


class SkillGraphShapeTest(unittest.TestCase):
    def test_every_entry_has_a_known_category_and_unique_name(self):
        names = [name for entries in SKILLS.values() for name, _, _ in entries]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(SKILLS), set(CATEGORIES))
        for name, info in IT_SKILL_GRAPH["relations"].items():
            self.assertEqual(info["canonical_name"], name)
            self.assertIn(info["category"], CATEGORIES)

    def test_every_related_tag_is_a_plain_string(self):
        for info in IT_SKILL_GRAPH["relations"].values():
            for tag in info["tags"]:
                self.assertTrue(isinstance(tag, str) and tag.strip())

    def test_keeps_original_aliases_and_relations(self):
        aliases = IT_SKILL_GRAPH["aliases"]
        for alias, canonical in {"pytorch": "PyTorch", "파이토치": "PyTorch", "aws s3": "Amazon S3",
                "s3": "Amazon S3", "aws": "AWS", "아마존웹서비스": "AWS", "msa": "Microservice Architecture",
                "spring boot": "Spring Boot", "스프링부트": "Spring Boot", "java": "Java",
                "딥러닝": "Deep Learning", "머신러닝": "Machine Learning", "ml": "Machine Learning"}.items():
            self.assertEqual(aliases[alias], canonical)
        self.assertEqual(IT_SKILL_GRAPH["relations"]["PyTorch"]["tags"],
            ["Deep Learning", "Machine Learning", "Python Framework"])


class LookupTest(unittest.TestCase):
    CASES = {
        # 대소문자
        "javascript": "JavaScript", "JAVASCRIPT": "JavaScript", "Javascript": "JavaScript",
        "typescript": "TypeScript", "postgresql": "PostgreSQL", "Postgresql": "PostgreSQL",
        "mysql": "MySQL", "graphql": "GraphQL", "grpc": "gRPC", "fastapi": "FastAPI",
        "nestjs": "NestJS", "ios": "iOS", "swiftui": "SwiftUI", "pgvector": "pgvector",
        # 띄어쓰기·점·하이픈·밑줄
        "Spring Boot": "Spring Boot", "springboot": "Spring Boot", "spring-boot": "Spring Boot",
        "spring_boot": "Spring Boot", "Next.js": "Next.js", "nextjs": "Next.js", "next js": "Next.js",
        "Node.js": "Node.js", "NodeJS": "Node.js", "node": "Node.js", "Vue.js": "Vue", "vuejs": "Vue",
        "React.js": "React", "ReactJS": "React", "Tailwind CSS": "Tailwind CSS",
        "tailwindcss": "Tailwind CSS", "Argo CD": "ArgoCD", "argocd": "ArgoCD",
        "GitHub Actions": "GitHub Actions", "github-actions": "GitHub Actions",
        "React Query": "React Query", "TanStack Query": "React Query", "scikit learn": "scikit-learn",
        "Jetpack Compose": "Jetpack Compose", "React Native": "React Native", "react-native": "React Native",
        "Unreal Engine 5": None, "Unreal Engine": "Unreal Engine", "UE5": "Unreal Engine",
        # 약어·다른 이름
        "k8s": "Kubernetes", "JS": "JavaScript", "TS": "TypeScript", "golang": "Go",
        "postgres": "PostgreSQL", "mssql": "SQL Server", "MS SQL": "SQL Server", "cpp": "C++",
        "csharp": "C#", "dotnet": ".NET", ".NET Core": ".NET", "ASP.NET Core": "ASP.NET",
        "sklearn": "scikit-learn", "LLM API": "LLM", "html5": "HTML", "css3": "CSS",
        "Amazon Web Services": "AWS", "Google Cloud": "GCP", "EC2": "Amazon EC2",
        "Docker Compose": "Docker", "pyspark": "Spark", "Apache Kafka": "Kafka",
        # 한글 표기
        "자바": "Java", "자바스크립트": "JavaScript", "파이썬": "Python", "코틀린": "Kotlin",
        "스프링": "Spring", "스프링 부트": "Spring Boot", "리액트": "React", "쿠버네티스": "Kubernetes",
        "도커": "Docker", "레디스": "Redis", "카프카": "Kafka", "플러터": "Flutter", "안드로이드": "Android",
        "언리얼 엔진": "Unreal Engine", "파이토치": "PyTorch", "텐서플로우": "TensorFlow",
        "자연어처리": "NLP", "벡터 DB": "Vector DB", "깃허브": "GitHub",
        # 복수형·제품 기능명·도구 이름 변형
        "LLM APIs": "LLM", "Cursor IDE": "Cursor", "Swift Concurrency": "Swift",
        "React Context": "React", "React Compiler": "React", "Figma Code Connect": "Figma",
        "Figma AI": "Figma", "next-auth": "NextAuth", "Neon DB": "Neon", "Tanstack Query": "React Query",
        "shadcn/ui": "shadcn/ui", "Argo CD ": "ArgoCD", "Grafana Loki": "Loki",
        # 기호가 의미를 가지는 이름
        "C++": "C++", "c++": "C++", "C#": "C#", "C": "C", "R": "R",
    }

    def test_maps_spelling_variants_to_one_canonical_name(self):
        for name, expected in self.CASES.items():
            with self.subTest(name=name):
                match = lookup_skill(name)
                self.assertEqual(match.canonical if match else None, expected)

    def test_keeps_lookalike_skills_apart(self):
        pairs = [("Java", "JavaScript"), ("자바", "자바스크립트"), ("Spring", "Spring Boot"),
            ("C", "C++"), ("C", "C#"), ("C++", "C#"), ("React", "React Native"), ("SQL", "MySQL"),
            ("Jetpack Compose", "Docker Compose"), ("Go", "Google Cloud"), ("Yarn", "Yarn Berry")]
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(lookup_skill(a).canonical, lookup_skill(b).canonical)

    def test_categories(self):
        expected = {"Python": "language", "Django": "framework", "Flutter": "mobile",
            "MongoDB": "database", "AWS Lambda": "cloud", "Terraform": "devops", "Airflow": "data",
            "LangChain": "ai_ml", "Figma": "tool", "MSA": "concept", "REST API": "concept",
            "RESTful": "concept", "RDBMS": "concept", "MVVM": "concept", "TDD": "concept",
            "CI/CD": "concept", "Thread": "concept", "Agent": "concept", "Generative AI": "concept",
            "생성형 AI": "concept", "Search": "concept", "AI": "concept", "API": "concept", "SaaS": "concept",
            "A/B 테스트": "concept", "UI/UX": "concept", "HTTP": "concept", "Web": "concept", "GPU": "concept",
            "SoC": "concept", "Firmware": "concept", "Embedded": "concept", "async/await": "concept",
            "App Store": "concept", "Blockchain": "concept", "블록체인": "concept", "IaC": "concept",
            "Observability": "concept", "Multi-Cluster": "concept", "Post-mortem": "concept", "Kustomize": "devops", "FFmpeg": "tool", "Amplitude": "data"}
        for name, category in expected.items():
            with self.subTest(name=name):
                self.assertEqual(lookup_skill(name).category, category)

    def test_unknown_names_keep_their_spelling(self):
        for name in ("Uniform CSS", "LGTM", "Pixi Engine", "리더십", "커뮤니케이션"):
            with self.subTest(name=name):
                self.assertIsNone(lookup_skill(name))
                self.assertEqual(canonical_skill(name), name)
        self.assertEqual(canonical_skill("  Uniform   CSS "), "Uniform CSS")
        self.assertIsNone(canonical_skill("   "))

    def test_splits_unknown_compounds_only_when_a_part_is_known(self):
        self.assertEqual(split_skill_names("Unix/Linux"), ["Unix", "Linux"])
        self.assertEqual(split_skill_names("Java, Spring Boot"), ["Java", "Spring Boot"])
        for whole in ("CI/CD", "UI/UX", "A/B 테스트", "shadcn/ui", "TCP/IP", "Uniform CSS"):
            with self.subTest(whole=whole):
                self.assertEqual(split_skill_names(whole), [whole])
        self.assertEqual(split_skill_names(""), [])

    def test_plural_fallback_does_not_change_names_ending_in_s(self):
        for name in ("Kubernetes", "Redis", "Pandas", "Express", "AWS", "Jenkins"):
            with self.subTest(name=name):
                self.assertEqual(lookup_skill(name).canonical, name)

    def test_key_ignores_width_case_and_separators(self):
        self.assertEqual(skill_key("Ｎｅｘｔ．ｊｓ"), skill_key("next.js"))
        self.assertEqual(skill_key("Spring-Boot_3 / x"), "springboot3x")
        self.assertIn("nodejs", skill_keys("node"))
        self.assertEqual(skill_keys("Uniform CSS"), {"uniformcss"})


class ITSkillsTest(unittest.TestCase):
    def test_returns_canonical_and_searchable_tags_in_order_without_duplicates(self):
        canonical, searchable = normalize.IT_skills(
            ["spring boot", "Spring Boot", "springboot", "javascript", "JavaScript", "k8s", "리더십"])
        self.assertEqual(canonical, ["Spring Boot", "JavaScript", "Kubernetes", "리더십"])
        self.assertEqual(searchable, ["Spring Boot", "Java Framework", "Backend Framework", "Java",
            "Spring", "JavaScript", "Kubernetes", "리더십"])

    def test_no_title_case_damage(self):
        canonical, _ = normalize.IT_skills(["javascript", "postgresql", "next.js", "grpc", "iOS",
            "Uniform CSS", "LGTM"])
        self.assertEqual(canonical, ["JavaScript", "PostgreSQL", "Next.js", "gRPC", "iOS",
            "Uniform CSS", "LGTM"])

    def test_original_graph_behavior_is_kept(self):
        canonical, searchable = normalize.IT_skills(["파이토치", "s3", "MSA"])
        self.assertEqual(canonical, ["PyTorch", "Amazon S3", "Microservice Architecture"])
        for tag in ("Deep Learning", "Machine Learning", "Python Framework", "AWS", "Cloud Storage",
                "Cloud", "Backend Architecture", "System Design"):
            self.assertIn(tag, searchable)

    def test_splits_compound_keywords(self):
        canonical, _ = normalize.IT_skills(["Java/Spring Boot", "Unix/Linux"])
        self.assertEqual(canonical, ["Java", "Spring Boot", "Linux"])

    def test_ignores_empty_and_non_string_keywords(self):
        self.assertEqual(normalize.IT_skills(["", "  ", None, 3, "Java"]), (["Java"], ["Java", "Backend"]))
        self.assertEqual(normalize.IT_skills(None), ([], []))


if __name__ == "__main__":
    unittest.main()
