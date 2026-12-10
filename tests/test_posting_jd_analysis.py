"""POSTING_JD_ANALYSIS_* contract, storage and failure replies (WEI-16 ①), with a fake analyzer."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

POSTING_ID = "3b7e2a1c-0d4f-4a8e-9a51-6f2b8c1d9e10"
CHILD_ENV = "WEIVER_POSTING_JD_TEST_CHILD"


def analysis(status="OK"):
    """Analyzer output shape (contract ① plus internal `quote`)."""
    if status != "OK":
        return {"jd_status": "INSUFFICIENT", "job": None, "role": None, "experience_level": None,
                "responsibilities": [], "requirements": [], "tech_stack": [], "culture_signals": []}
    return {
        "jd_status": "OK", "job": "DEVELOPER", "role": "BACKEND",
        "experience_level": {"type": "EXPERIENCED", "min_years": 3},
        "responsibilities": ["결제 API 서버 개발"],
        "requirements": [
            {"kind": "REQUIRED", "text": "Java/Spring 서버 개발 3년 이상", "quote": "- Java/Spring 서버 개발 3년 이상",
             "skills": ["Java", "Spring"]},
            {"kind": "PREFERRED", "text": "Kafka 운영 경험", "quote": "- Kafka 운영 경험 우대", "skills": ["Kafka"]},
            {"kind": "REQUIRED", "text": "RDBMS 설계 경험", "quote": "- RDBMS 설계 경험", "skills": []},
        ],
        "tech_stack": [{"skill": "Java", "level": "REQUIRED"}, {"skill": "Spring", "level": "REQUIRED"},
                       {"skill": "Kafka", "level": "PREFERRED"}, {"skill": "AWS", "level": "MENTIONED"}],
        "culture_signals": [{"text": "데이터로 판단하는 문화", "source": "JD", "source_url": None}],
    }


class PostingFixture(unittest.IsolatedAsyncioTestCase):
    _initialized = None

    @classmethod
    def setUpClass(cls):
        from test_applicant_analysis import initialize_models
        if PostingFixture._initialized is None:
            PostingFixture._initialized = initialize_models()
        cls.base, cls.models = PostingFixture._initialized

    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool
        from test_applicant_analysis import load_dispatcher
        from services import posting_jd_analysis
        self.service = posting_jd_analysis
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.factory()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.when = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.analyzer = types.SimpleNamespace(analyze=MagicMock(return_value=analysis()), version="test-model#abc")
        patcher = patch.object(posting_jd_analysis, "_analyzer", self.analyzer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dispatcher = load_dispatcher()

    def request(self, description="[자격요건]\n- Java/Spring 서버 개발 3년 이상", *, seconds=0,
                applicant_id=42, event_id="posting-1", **extra):
        from models.event_queue import EventParser
        body = {"event_id": event_id, "event_type": "POSTING_JD_ANALYSIS_REQUESTED",
                "occurred_at": (self.when + timedelta(seconds=seconds)).isoformat(),
                "data": {"applicant_id": applicant_id, "posting_public_id": POSTING_ID, "company_name": "회사 A",
                         "position_name": "백엔드 개발자", "description": description, **extra}}
        import json
        return EventParser.validate_json(json.dumps(body))

    async def handle(self, event=None):
        await self.dispatcher.handle_posting_jd_analysis(event or self.request(), self.db, object())

    def published(self):
        call = self.dispatcher.publish_event.await_args
        return call.args[1], call.kwargs["routing_key"]

    def row(self):
        return self.db.query(self.models.PostingJdAnalysis).populate_existing().one()


class ContractRegression(PostingFixture):
    def test_request_ignores_an_url_spring_may_still_send(self):
        event = self.request(url="https://example.com/posting")
        self.assertEqual(str(event.data.posting_public_id), POSTING_ID)
        self.assertFalse(hasattr(event.data, "url"))

    def test_request_needs_a_uuid_and_the_posting_text(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            self.request(applicant_id="not-a-number")
        from models.event_queue import EventParser
        with self.assertRaises(ValidationError):
            EventParser.validate_json('{"event_id": "x", "event_type": "POSTING_JD_ANALYSIS_REQUESTED", '
                '"occurred_at": "2026-12-08T00:00:00+00:00", "data": {"applicant_id": 1, '
                '"posting_public_id": "not-a-uuid", "company_name": "A", "position_name": "B", "description": "C"}}')

    def test_requirement_ids_count_each_kind_and_quotes_stay_internal(self):
        result = self.service.completed_result(self.request().data, analysis())
        self.assertEqual([(r["requirement_id"], r["kind"]) for r in result["requirements"]],
                         [("R1", "REQUIRED"), ("P1", "PREFERRED"), ("R2", "REQUIRED")])
        self.assertNotIn("quote", str(result))
        from models.event_queue import PostingJdAnalysisCompletedData
        self.assertEqual(PostingJdAnalysisCompletedData.model_validate(result).outcome, "SUCCEEDED")


class HandlerRegression(PostingFixture):
    async def test_first_request_stores_commits_then_replies(self):
        async def publish(channel, event, routing_key):
            with self.factory() as other:
                stored = other.query(self.models.PostingJdAnalysis).one()
                self.assertEqual(stored.completed_result, event.data.model_dump(mode="json"))
        self.dispatcher.publish_event.side_effect = publish
        await self.handle()
        sent, routing_key = self.published()
        self.assertEqual(routing_key, "posting.jd.analysis.completed")
        self.assertEqual((sent.correlation_id, sent.data.outcome, sent.data.jd_status), ("posting-1", "SUCCEEDED", "OK"))
        self.assertNotEqual(sent.event_id, "posting-1")
        row = self.row()
        self.assertEqual((row.applicant_id, row.analyzer_version), (42, "test-model#abc"))
        self.assertEqual(row.analysis["requirements"][0]["quote"], "- Java/Spring 서버 개발 3년 이상")

    async def test_redelivery_replays_the_stored_reply_without_the_model(self):
        await self.handle()
        first, _ = self.published()
        await self.handle(self.request(event_id="posting-1-again", seconds=5))
        second, _ = self.published()
        self.analyzer.analyze.assert_called_once()
        self.assertEqual(second.data, first.data)
        self.assertEqual(second.correlation_id, "posting-1-again")

    async def test_a_newer_edit_replaces_the_stored_analysis(self):
        await self.handle()
        self.analyzer.analyze.return_value = analysis("INSUFFICIENT")
        await self.handle(self.request("이미지 공고", seconds=10, event_id="posting-2"))
        self.assertEqual(self.analyzer.analyze.call_count, 2)
        self.assertEqual((self.row().jd_status, self.row().request_event_id), ("INSUFFICIENT", "posting-2"))

    async def test_an_older_edit_arriving_late_is_dropped_without_a_reply(self):
        await self.handle(self.request("새 공고 내용", seconds=10, event_id="posting-2"))
        self.dispatcher.publish_event.reset_mock()
        await self.handle(self.request("예전 공고 내용", seconds=0, event_id="posting-1"))
        self.dispatcher.publish_event.assert_not_awaited()
        self.analyzer.analyze.assert_called_once()
        self.assertEqual(self.row().request_event_id, "posting-2")

    async def test_an_older_edit_after_the_same_text_was_resent_is_dropped(self):
        await self.handle(self.request("A 내용", seconds=0, event_id="a-t0"))
        await self.handle(self.request("A 내용", seconds=20, event_id="a-t20"))
        self.dispatcher.publish_event.reset_mock()
        await self.handle(self.request("B 내용", seconds=10, event_id="b-t10"))
        self.dispatcher.publish_event.assert_not_awaited()
        self.analyzer.analyze.assert_called_once()
        self.assertEqual(self.row().request_event_id, "a-t20")

    async def test_redelivering_an_old_request_keeps_the_newer_ordering_point(self):
        await self.handle(self.request("A 내용", seconds=20, event_id="a-t20"))
        await self.handle(self.request("A 내용", seconds=0, event_id="a-t0"))
        self.assertEqual(self.dispatcher.publish_event.await_count, 2)
        self.assertEqual(self.row().request_event_id, "a-t20")

    async def test_another_applicants_posting_is_a_conflict(self):
        await self.handle()
        from services.analysis_errors import SubmissionConflictError
        with self.assertRaises(SubmissionConflictError):
            await self.handle(self.request("다른 내용", seconds=5, applicant_id=7))

    async def test_insufficient_posting_succeeds_with_empty_results(self):
        self.analyzer.analyze.return_value = analysis("INSUFFICIENT")
        await self.handle()
        sent, _ = self.published()
        self.assertEqual((sent.data.outcome, sent.data.jd_status, sent.data.error), ("SUCCEEDED", "INSUFFICIENT", None))
        self.assertEqual((sent.data.requirements, sent.data.tech_stack, sent.data.experience_level), ([], [], None))

    async def test_a_concurrent_delivery_reuses_the_first_stored_result(self):
        event = self.request()
        with self.factory() as other:
            self.service.save_result(other, event, analysis(), "first")
            other.commit()
        changed = analysis()
        changed["requirements"].reverse()
        reused = self.service.save_result(self.db, event, changed, "second")
        self.assertEqual(reused["requirements"][0]["text"], "Java/Spring 서버 개발 3년 이상")
        self.assertEqual(self.row().analyzer_version, "first")


class FailureRegression(PostingFixture):
    async def fail(self, error_source):
        event = self.request()
        with self.assertRaises(Exception) as caught:
            await self.handle(event)
        self.db.rollback()
        self.dispatcher.publish_event.reset_mock()
        await self.dispatcher.publish_analysis_failure(event.model_dump_json(), caught.exception, object())
        sent, routing_key = self.published()
        self.assertEqual(routing_key, "posting.jd.analysis.completed")
        self.assertEqual((sent.correlation_id, sent.data.outcome, sent.data.jd_status), (event.event_id, "FAILED", None))
        self.assertEqual(self.db.query(self.models.PostingJdAnalysis).count(), 0)
        return sent.data.error.stage, sent.data.error.code

    async def test_provider_failure_is_llm_unavailable(self):
        from modules.jd_analysis import JdAnalysisError
        self.analyzer.analyze.side_effect = JdAnalysisError("Synthetic provider failure")
        self.assertEqual(await self.fail("provider"), ("JD_ANALYSIS", "LLM_UNAVAILABLE"))

    async def test_database_failure_is_db_error(self):
        from sqlalchemy.exc import OperationalError
        with patch.object(self.service, "save_result", side_effect=OperationalError("Synthetic", {}, Exception())):
            self.assertEqual(await self.fail("db"), ("JD_ANALYSIS", "DB_ERROR"))

    async def test_unexpected_failure_is_internal(self):
        self.analyzer.analyze.side_effect = KeyError("synthetic bug")
        self.assertEqual(await self.fail("bug"), ("JD_ANALYSIS", "INTERNAL"))


def topic_matches(pattern, key):
    """RabbitMQ topic match: `*` is one word, `#` is zero or more words."""
    def match(p, k):
        if not p:
            return not k
        if p[0] == "#":
            return any(match(p[1:], k[i:]) for i in range(len(k) + 1))
        return bool(k) and p[0] in ("*", k[0]) and match(p[1:], k[1:])
    return match(pattern.split("."), key.split("."))


class RoutingRegression(unittest.TestCase):
    """The routing keys reach the queues: AI's bindings here, Spring's `#.completed` (RabbitTopologyConfig)."""

    def key(self, event_type):
        from models.event_queue import EventType
        return EventType(event_type).value.lower().replace("_", ".")

    def test_request_reaches_the_ai_queue(self):
        from mq.queue import BINDING_KEYS
        key = self.key("POSTING_JD_ANALYSIS_REQUESTED")
        self.assertEqual(key, "posting.jd.analysis.requested")
        self.assertTrue(any(topic_matches(pattern, key) for pattern in BINDING_KEYS))
        # mq/connection.py binds the AI DLQ to the dead-letter exchange with "#.requested".
        self.assertTrue(topic_matches("#.requested", key))

    def test_reply_reaches_spring_and_not_the_ai_queue(self):
        from mq.queue import BINDING_KEYS
        key = self.key("POSTING_JD_ANALYSIS_COMPLETED")
        self.assertEqual(key, "posting.jd.analysis.completed")
        self.assertTrue(topic_matches("#.completed", key))
        self.assertFalse(any(topic_matches(pattern, key) for pattern in BINDING_KEYS))

    def test_matcher(self):
        self.assertTrue(topic_matches("#.requested", "a.b.requested"))
        self.assertFalse(topic_matches("#.requested", "a.requested.x"))
        self.assertTrue(topic_matches("interview.transcript.save.requested", "interview.transcript.save.requested"))


class IsolatedRegression(unittest.TestCase):
    def test_posting_jd_regressions(self):
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
            env=dict(os.environ, **{CHILD_ENV: "1"}), text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stderr, end="")


def load_tests(loader, tests, pattern):
    # The fixtures replace models.database in sys.modules, so they run in a child process.
    classes = (ContractRegression, HandlerRegression, FailureRegression) \
        if os.getenv(CHILD_ENV) == "1" else (RoutingRegression, IsolatedRegression)
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
