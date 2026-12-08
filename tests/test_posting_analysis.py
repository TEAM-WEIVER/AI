"""POSTING_ANALYSIS_* contract and routing (WEI-16 ②)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_posting_jd_analysis import topic_matches  # noqa: E402

POSTING_ID = "3b7e2a1c-0d4f-4a8e-9a51-6f2b8c1d9e10"
CHILD_ENV = "WEIVER_POSTING_ANALYSIS_TEST_CHILD"

# Contract document section ② reply example (docs/ is not tracked, so it is copied here).
CONTRACT_EXAMPLE = {
    "applicant_id": 42,
    "posting_public_id": POSTING_ID,
    "submission_version": 1,
    "outcome": "SUCCEEDED",
    "error": None,
    "jd_status": "OK",
    "job": "DEVELOPER",
    "role": "BACKEND",
    "skill_tags": ["java", "spring", "mysql", "redis"],
    "portfolio_status": "pdf",
    "portfolio_issue": None,
    "requirement_coverage": [
        {"requirement_id": "R1", "kind": "REQUIRED", "text": "Java/Spring 기반 서버 개발 3년 이상",
         "status": "PARTIAL", "sources": ["RESUME", "PORTFOLIO"]},
        {"requirement_id": "R2", "kind": "REQUIRED", "text": "RDBMS 설계 및 쿼리 튜닝 경험",
         "status": "MET", "sources": ["PORTFOLIO"]},
        {"requirement_id": "P1", "kind": "PREFERRED", "text": "Kafka 등 메시지 큐 운영 경험",
         "status": "NOT_EVIDENCED", "sources": []},
    ],
}


def request_body(**overrides):
    """A valid ② request envelope. `overrides` replace keys inside `data`."""
    data = {
        "applicant_id": 42,
        "applicant_name": "지원자 A",
        "posting_public_id": POSTING_ID,
        "submission_version": 1,
        "posting": {"company_name": "회사 B", "position_name": "백엔드 개발자",
                    "description": "[자격요건]\n- Java/Spring 서버 개발 3년 이상"},
        "educations": [{"education_level": "학사", "school_name": "가상대학교", "major": "컴퓨터공학",
                        "graduation_status": "졸업"}],
        "experiences": [{"experience_name": "회사 A", "position_title": "백엔드", "employment_type": "정규직",
                         "start_date": "2021-03", "end_date": None, "responsibilities": "주문 API 개발"}],
        "certifications": ["정보처리기사"],
        "awards": [{"id": 1, "award_name": "사내 해커톤 우수상", "issuer": "회사 A", "award_date": "2022-11"}],
        "essay": [{"question": "지원 동기", "answer": "서버 개발 경험을 살려 기여하고 싶습니다."}],
        "portfolio": None,
    }
    data.update(overrides)
    return {"event_id": "posting-analysis-1", "event_type": "POSTING_ANALYSIS_REQUESTED",
            "occurred_at": "2026-12-09T00:00:00+00:00", "data": data}


class ContractRegression(unittest.TestCase):
    def test_request_ignores_url_and_needs_no_essay_id(self):
        from models.event_queue import EventParser
        body = request_body()
        body["data"]["posting"]["url"] = "https://example.com"
        event = EventParser.validate_json(json.dumps(body))
        self.assertFalse(hasattr(event.data.posting, "url"))
        self.assertEqual(event.data.essay[0].question, "지원 동기")

    def test_request_rejects_version_zero_and_missing_posting(self):
        from pydantic import ValidationError
        from models.event_queue import EventParser
        for data in ({"submission_version": 0}, {"posting": None}):
            with self.assertRaises(ValidationError):
                EventParser.validate_json(json.dumps(request_body(**data)))

    def test_contract_example_reply_validates(self):
        from models.event_queue import PostingAnalysisCompletedData
        reply = PostingAnalysisCompletedData.model_validate(CONTRACT_EXAMPLE)
        self.assertEqual(reply.requirement_coverage[0].sources, ["RESUME", "PORTFOLIO"])

    def test_reply_parses_through_the_event_union(self):
        from models.event_queue import EventParser
        body = {"event_id": "x", "event_type": "POSTING_ANALYSIS_COMPLETED",
                "occurred_at": "2026-12-09T00:00:00+00:00", "data": CONTRACT_EXAMPLE}
        self.assertEqual(EventParser.validate_json(json.dumps(body)).data.outcome, "SUCCEEDED")


class RoutingRegression(unittest.TestCase):
    """The routing keys reach the queues: AI's bindings here, Spring's `#.completed` (RabbitTopologyConfig)."""

    def key(self, event_type):
        from models.event_queue import EventType
        return EventType(event_type).value.lower().replace("_", ".")

    def test_request_reaches_ai_queue_and_dlq(self):
        from mq.queue import BINDING_KEYS
        key = self.key("POSTING_ANALYSIS_REQUESTED")
        self.assertEqual(key, "posting.analysis.requested")
        self.assertTrue(any(topic_matches(pattern, key) for pattern in BINDING_KEYS))
        self.assertTrue(topic_matches("#.requested", key))

    def test_reply_reaches_spring_only(self):
        from mq.queue import BINDING_KEYS
        key = self.key("POSTING_ANALYSIS_COMPLETED")
        self.assertEqual(key, "posting.analysis.completed")
        self.assertTrue(topic_matches("#.completed", key))
        self.assertFalse(any(topic_matches(pattern, key) for pattern in BINDING_KEYS))


class IsolatedRegression(unittest.TestCase):
    def test_posting_analysis_regressions(self):
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
            env=dict(os.environ, **{CHILD_ENV: "1"}), text=True, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stderr, end="")


class ChildHarness(unittest.TestCase):
    """Keeps the child suite non-empty until the DB classes land (an empty suite exits 5)."""

    def test_child_env_is_set(self):
        self.assertEqual(os.getenv(CHILD_ENV), "1")


# Parent-process classes run in the normal suite; classes that replace models.database run in the child.
PARENT_CLASSES = (ContractRegression, RoutingRegression, IsolatedRegression)
CHILD_CLASSES = (ChildHarness,)


def load_tests(loader, tests, pattern):
    classes = CHILD_CLASSES if os.getenv(CHILD_ENV) == "1" else PARENT_CLASSES
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
