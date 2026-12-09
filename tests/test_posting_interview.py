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


def req(rid, kind, status):
    """interview_focus-shaped item."""
    return {"requirement_id": rid, "kind": kind, "text": f"text {rid}", "status": status,
            "mode": "DEEPEN" if status in ("MET", "PARTIAL") else "PROBE",
            "skills": ["Java"], "evidence_quotes": []}


def ids(topics):
    return [(t["question_number"], t["requirement_id"], t["mode"]) for t in topics]


class TopicRules(unittest.TestCase):
    F = [req("R1", "REQUIRED", "PARTIAL"), req("R2", "REQUIRED", "MET"), req("R3", "REQUIRED", "NOT_EVIDENCED"),
         req("P1", "PREFERRED", "MET"), req("P2", "PREFERRED", "NOT_EVIDENCED")]

    def test_strength_then_weakness(self):
        from modules.posting_focus import pick_interview_topics
        self.assertEqual(ids(pick_interview_topics(self.F, {}, [1, 2], True)), [(1, "R1", "DEEPEN"), (2, "R3", "PROBE")])

    def test_portfolio_only_strength_is_skipped(self):
        from modules.posting_focus import pick_interview_topics
        F = self.F
        self.assertEqual(ids(pick_interview_topics(F, {"R1": ["PORTFOLIO"]}, [1, 2], True)),
                         [(1, "R2", "DEEPEN"), (2, "R3", "PROBE")])
        self.assertEqual(ids(pick_interview_topics(F, {"R1": ["PORTFOLIO"]}, [1, 2], False))[0], (1, "R1", "DEEPEN"))

    def test_missing_side_falls_back_in_priority_order(self):
        from modules.posting_focus import pick_interview_topics
        no_weak = [f for f in self.F if f["requirement_id"] not in ("R3", "P2")]
        self.assertEqual(ids(pick_interview_topics(no_weak, {}, [1, 2], True)), [(1, "R1", "DEEPEN"), (2, "R2", "DEEPEN")])
        only_weak = [req("R3", "REQUIRED", "NOT_EVIDENCED")]
        self.assertEqual(ids(pick_interview_topics(only_weak, {}, [1, 2], True)), [(1, "R3", "PROBE")])

    def test_preferred_fills_when_no_required_on_that_side(self):
        from modules.posting_focus import pick_interview_topics
        pref = [req("R2", "REQUIRED", "MET"), req("P2", "PREFERRED", "NOT_EVIDENCED")]
        self.assertEqual(ids(pick_interview_topics(pref, {}, [1, 2], True)), [(1, "R2", "DEEPEN"), (2, "P2", "PROBE")])

    def test_three_slots_without_portfolio(self):
        from modules.posting_focus import pick_interview_topics
        self.assertEqual(ids(pick_interview_topics(self.F, {}, [1, 2, 3], False)),
                         [(1, "R1", "DEEPEN"), (2, "R3", "PROBE"), (3, "R2", "DEEPEN")])

    def test_mentioned_skill_only_fills_leftover_slots(self):
        from modules.posting_focus import pick_interview_topics
        mentioned = {"requirement_id": None, "kind": "MENTIONED", "text": "Redis", "status": None, "mode": "DEEPEN",
                     "skills": ["Redis"], "evidence_quotes": []}
        self.assertEqual(ids(pick_interview_topics([self.F[2], mentioned], {}, [1, 2], True)),
                         [(1, "R3", "PROBE"), (2, None, "DEEPEN")])

    def test_empty_focus_gives_no_topics(self):
        from modules.posting_focus import pick_interview_topics
        self.assertEqual(pick_interview_topics([], {}, [1, 2], True), [])

    def test_inputs_are_not_mutated(self):
        import copy
        from modules.posting_focus import pick_interview_topics
        focus, sources = copy.deepcopy(self.F), {"R1": ["PORTFOLIO"]}
        topics = pick_interview_topics(focus, sources, [1, 2], True)
        topics[0]["skills"].append("X")
        self.assertEqual(focus, self.F)
        self.assertEqual(sources, {"R1": ["PORTFOLIO"]})

    def test_jd_topics_required_first_without_mode(self):
        from modules.posting_focus import jd_topics
        reqs = [{"requirement_id": "P1", "kind": "PREFERRED", "text": "p", "skills": []},
                {"requirement_id": "R1", "kind": "REQUIRED", "text": "r", "skills": ["Java"]}]
        self.assertEqual(ids(jd_topics(reqs, [1, 2])), [(1, "R1", None), (2, "P1", None)])


# Child-process classes (later tasks add TopicRules, PinningRegression, HandlerRegression here).
PARENT_CLASSES = (IsolatedRegression,)
CHILD_CLASSES = (ContractRegression, TopicRules)


def load_tests(loader, tests, pattern):
    classes = CHILD_CLASSES if os.getenv(CHILD_ENV) == "1" else PARENT_CLASSES
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
