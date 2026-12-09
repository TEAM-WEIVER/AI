"""Interview <-> posting analysis linkage (WEI-16 ③)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_posting_analysis import POSTING_ID  # noqa: E402

CHILD_ENV = "WEIVER_POSTING_INTERVIEW_TEST_CHILD"
SESSION_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
LEGACY_DIGEST = "eca871a45481b3434786b9dcead3e0a1147e1c690d70825220b5377c14d60651"  # request_sha256 of question_body() before posting_public_id existed


def parse(body):
    from models.event_queue import EventParser
    return EventParser.validate_json(json.dumps(body))


def question_body(**data):
    body = {"event_id": "iq-1", "event_type": "INTERVIEW_QUESTION_REQUESTED",
            "occurred_at": "2026-12-10T00:00:00+00:00",
            "data": {"applicant_id": 42, "applicant_name": "지원자 A", "interview_session_id": SESSION_ID,
                     "last_question_code": None, "sequence": 1, "job": "DEVELOPER", "role": "BACKEND",
                     "last_interview": {"question": None, "answer": None}}}
    body["data"].update(data)
    return body


def report_body(**data):
    body = {"event_id": "ir-1", "event_type": "INTERVIEW_REPORT_REQUESTED",
            "occurred_at": "2026-12-10T00:00:00+00:00",
            "data": {"applicant_id": 42, "interview_session_id": SESSION_ID}}
    body["data"].update(data)
    return body


class ContractRegression(unittest.TestCase):
    def test_question_and_report_requests_take_optional_posting_id(self):
        from pydantic import ValidationError
        q = question_body()
        self.assertIsNone(parse(q).data.posting_public_id)
        q["data"]["posting_public_id"] = POSTING_ID
        self.assertEqual(str(parse(q).data.posting_public_id), POSTING_ID)
        self.assertIsNone(parse(report_body()).data.posting_public_id)
        r = report_body(posting_public_id=POSTING_ID)
        self.assertEqual(str(parse(r).data.posting_public_id), POSTING_ID)
        q["data"]["posting_public_id"] = "not-a-uuid"
        with self.assertRaises(ValidationError):
            parse(q)

    def test_request_digest_ignores_a_missing_posting_id(self):
        from services.interview_evidence import request_sha256
        base = parse(question_body()).data
        self.assertEqual(request_sha256(base), LEGACY_DIGEST)
        with_posting = parse(question_body(posting_public_id=POSTING_ID)).data
        self.assertNotEqual(request_sha256(with_posting), LEGACY_DIGEST)


class IsolatedRegression(unittest.TestCase):
    def test_posting_interview_regressions(self):
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
            env=dict(os.environ, **{CHILD_ENV: "1"}), text=True, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stderr, end="")


# Child-process classes (later tasks add TopicRules, PinningRegression, HandlerRegression here).
PARENT_CLASSES = (IsolatedRegression,)
CHILD_CLASSES = (ContractRegression,)


def load_tests(loader, tests, pattern):
    classes = CHILD_CLASSES if os.getenv(CHILD_ENV) == "1" else PARENT_CLASSES
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
