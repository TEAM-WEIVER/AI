import json
import unittest
from types import SimpleNamespace

from modules.jd_analysis import JdAnalysisError, JdAnalyzer, ground, segment

POSTING = """주요업무
- 결제 API 서버 개발
자격요건
- Java, Spring Boot 기반 서버 개발 경력 3년 이상
- MySQL 사용 경험
우대사항
- Kafka 운영 경험"""


def _unit_id(units, text):
    return next(u["id"] for u in units if text in u["text"])


class FakePredictor:
    def __init__(self, build):
        self.build, self.calls = build, []

    def __call__(self, **inputs):
        self.calls.append(inputs)
        return SimpleNamespace(analysis=self.build(json.loads(inputs["units"])))


def _good(units):
    uid = lambda t: _unit_id(units, t)
    return {
        "sections": {"RESPONSIBILITY": [uid("결제 API")], "REQUIRED": [uid("Java"), uid("MySQL")],
            "PREFERRED": [uid("Kafka")], "CULTURE": []},
        "jd_status": "OK", "job": "DEVELOPER", "role": "BACKEND",
        "experience_level": {"type": "EXPERIENCED", "min_years": 3},
        "requirements": [
            {"unit_id": uid("Java"), "kind": "REQUIRED", "text": "Java/Spring Boot 서버 개발 3년 이상", "skills": ["Java", "Spring Boot"]},
            {"unit_id": uid("MySQL"), "kind": "REQUIRED", "text": "MySQL 사용 경험", "skills": ["MySQL"]},
            {"unit_id": uid("Kafka"), "kind": "PREFERRED", "text": "Kafka 운영 경험", "skills": ["Kafka"]},
        ],
        "tech_stack": [{"skill": "Java", "level": "REQUIRED"}, {"skill": "Kafka", "level": "PREFERRED"}],
    }


class SegmentTest(unittest.TestCase):
    def test_splits_tab_joined_cells_and_strips_invisible_characters(self):
        units = segment("담당 업무\tㆍ웹 어플리케이션​ 백엔드 개발\nㆍ서비스 서버 개발")
        self.assertEqual([u["text"] for u in units], ["담당 업무", "ㆍ웹 어플리케이션 백엔드 개발", "ㆍ서비스 서버 개발"])
        self.assertEqual([u["id"] for u in units], ["u1", "u2", "u3"])

    def test_splits_long_prose_into_sentences(self):
        prose = ("저희는 크리에이터를 위한 영상 편집 웹 서비스를 만들고 있어요. "
            "함께하고 싶은 분은 React와 Node.js로 서비스를 처음부터 끝까지 만들어 본 분이에요. "
            "경력은 따지지 않아요.")
        texts = [u["text"] for u in segment(prose)]
        self.assertEqual(len(texts), 3)
        self.assertTrue(texts[1].startswith("함께하고 싶은 분은"))


class GroundTest(unittest.TestCase):
    def test_maps_valid_output_to_contract_shape_with_verbatim_quotes(self):
        units = segment(POSTING)
        result = ground(_good(units), units)
        self.assertEqual(result["jd_status"], "OK")
        self.assertEqual(result["experience_level"], {"type": "EXPERIENCED", "min_years": 3})
        self.assertEqual([r["kind"] for r in result["requirements"]], ["REQUIRED", "REQUIRED", "PREFERRED"])
        self.assertEqual(result["requirements"][0]["quote"], "- Java, Spring Boot 기반 서버 개발 경력 3년 이상")
        levels = {t["skill"]: t["level"] for t in result["tech_stack"]}
        self.assertEqual(levels, {"Java": "REQUIRED", "Kafka": "PREFERRED", "Spring Boot": "REQUIRED", "MySQL": "REQUIRED"})
        self.assertEqual(result["responsibilities"], ["결제 API 서버 개발"])

    def test_drops_invented_ids_bad_kinds_and_responsibility_units(self):
        units = segment(POSTING)
        raw = _good(units)
        resp = _unit_id(units, "결제 API")
        raw["requirements"] += [
            {"unit_id": "u999", "kind": "REQUIRED", "text": "지어낸 요건"},
            {"unit_id": resp, "kind": "REQUIRED", "text": "주요업무를 요건으로"},
            {"unit_id": _unit_id(units, "MySQL"), "kind": "PREFERRED", "text": "중복"},
            {"unit_id": _unit_id(units, "자격요건"), "kind": "MUST", "text": "잘못된 종류"},
        ]
        result = ground(raw, units)
        self.assertEqual(len(result["requirements"]), 3)
        self.assertNotIn("지어낸 요건", [r["text"] for r in result["requirements"]])

    def test_clamps_enums_and_years(self):
        units = segment(POSTING)
        raw = _good(units)
        raw.update(job="ENGINEER", role="BACKEND",
            experience_level={"type": "ANY", "min_years": 3})
        result = ground(raw, units)
        self.assertEqual(result["job"], "OTHER")
        self.assertEqual(result["experience_level"], {"type": "ANY", "min_years": None})
        raw.update(job="DEVELOPER", role="SERVER", experience_level={"type": "EXPERIENCED", "min_years": "3"})
        result = ground(raw, units)
        self.assertEqual(result["role"], "OTHER_DEV")
        self.assertIsNone(result["experience_level"]["min_years"])

    def test_normalizes_tech_names_and_drops_concepts_and_unseen_names(self):
        units = segment(POSTING + "\n- 쿠버네티스, MSA 환경 경험")
        raw = _good(units)
        raw["requirements"][0]["skills"] = ["java", "springboot", "RESTful"]
        raw["tech_stack"] = [{"skill": "JAVA", "level": "REQUIRED"}, {"skill": "mysql", "level": "MENTIONED"},
            {"skill": "k8s", "level": "MENTIONED"}, {"skill": "MSA", "level": "MENTIONED"},
            {"skill": "Generative AI", "level": "REQUIRED"}, {"skill": "Redis", "level": "PREFERRED"},
            {"skill": "Kafka Streams", "level": "PREFERRED"}]
        result = ground(raw, units)
        levels = {t["skill"]: t["level"] for t in result["tech_stack"]}
        self.assertEqual(levels, {"Java": "REQUIRED", "MySQL": "REQUIRED", "Kubernetes": "MENTIONED",
            "Spring Boot": "REQUIRED", "Kafka": "PREFERRED"})
        self.assertEqual(result["requirements"][0]["skills"], ["Java", "Spring Boot"])

    def test_tech_only_inside_a_preferred_aside_is_preferred(self):
        posting = ("자격요건\n- RDBMS 기반 데이터 모델링 경험 (MariaDB, MySQL, PostgreSQL 등 경험 우대)\n"
            "- Java 개발 경험\n- PostgreSQL 운영 경험\n기술스택\nMySQL")
        units = segment(posting)
        uid = lambda t: _unit_id(units, t)
        raw = {"jd_status": "OK", "job": "DEVELOPER", "role": "BACKEND",
            "requirements": [
                {"unit_id": uid("RDBMS"), "kind": "REQUIRED", "text": "RDBMS 모델링",
                    "skills": ["RDBMS", "MariaDB", "MySQL", "PostgreSQL"]},
                {"unit_id": uid("Java"), "kind": "REQUIRED", "text": "Java", "skills": ["Java"]},
                {"unit_id": uid("운영"), "kind": "REQUIRED", "text": "PostgreSQL 운영", "skills": ["PostgreSQL"]}],
            "tech_stack": [{"skill": "MySQL", "level": "REQUIRED"}]}
        levels = {t["skill"]: t["level"] for t in ground(raw, units)["tech_stack"]}
        self.assertEqual(levels, {"MariaDB": "PREFERRED", "MySQL": "PREFERRED", "PostgreSQL": "REQUIRED",
            "Java": "REQUIRED"})

    def test_repeated_lines_and_compound_tech_names(self):
        posting = ("자격요건\n- 단위 테스트 작성 경험, Agentic AI 이해\n- 원활한 커뮤니케이션 능력\n- Docker 및 Unix/Linux 기반 개발 경험\n"
            "- 원활한 커뮤니케이션 능력\n• 원활한 커뮤니케이션 능력\n기술 스택\nLLM APIs, Cursor IDE")
        units = segment(posting)
        ids = [u["id"] for u in units if "커뮤니케이션" in u["text"]]
        docker = _unit_id(units, "Docker")
        raw = {"jd_status": "OK", "job": "DEVELOPER", "role": "BACKEND",
            "requirements": [{"unit_id": i, "kind": "REQUIRED", "text": "커뮤니케이션"} for i in ids]
                + [{"unit_id": docker, "kind": "REQUIRED", "text": "Docker", "skills": ["Docker", "Unix/Linux"]}],
            "tech_stack": [{"skill": "LLM APIs", "level": "MENTIONED"}, {"skill": "Cursor IDE", "level": "MENTIONED"},
                {"skill": "UI/UX", "level": "MENTIONED"}, {"skill": "단위 테스트", "level": "REQUIRED"},
                {"skill": "Agentic AI", "level": "MENTIONED"}]}
        result = ground(raw, units)
        self.assertEqual(len(ids), 3)
        self.assertEqual(len(result["requirements"]), 2)
        self.assertEqual(result["requirements"][1]["skills"], ["Docker", "Linux"])
        levels = {t["skill"]: t["level"] for t in result["tech_stack"]}
        self.assertEqual(levels, {"LLM": "MENTIONED", "Cursor": "MENTIONED", "Docker": "REQUIRED", "Linux": "REQUIRED"})

    def test_insufficient_or_unusable_output_returns_empty_analysis(self):
        units = segment(POSTING)
        for raw in (None, "not json", {"jd_status": "INSUFFICIENT"}, {"jd_status": "OK", "requirements": []}):
            with self.subTest(raw=raw):
                result = ground(raw, units)
                self.assertEqual(result["jd_status"], "INSUFFICIENT")
                self.assertEqual(result["requirements"], [])
                self.assertEqual(result["tech_stack"], [])


class AnalyzerTest(unittest.TestCase):
    def test_short_posting_skips_the_provider(self):
        fake = FakePredictor(_good)
        result = JdAnalyzer(predictor=fake).analyze("회사", "개발자", "백엔드 개발자 모집합니다.")
        self.assertEqual(result["jd_status"], "INSUFFICIENT")
        self.assertEqual(fake.calls, [])

    def test_passes_units_and_grounds_the_reply(self):
        fake = FakePredictor(_good)
        result = JdAnalyzer(predictor=fake).analyze("가상페이", "백엔드 개발자", POSTING)
        self.assertEqual(fake.calls[0]["company_name"], "가상페이")
        self.assertEqual(len(result["requirements"]), 3)

    def test_provider_failure_raises_without_posting_text(self):
        def boom(**_):
            raise RuntimeError("provider said: " + POSTING)
        with self.assertRaises(JdAnalysisError) as ctx:
            JdAnalyzer(predictor=boom).analyze("회사", "개발자", POSTING)
        self.assertNotIn("Java", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)


if __name__ == "__main__":
    unittest.main()
