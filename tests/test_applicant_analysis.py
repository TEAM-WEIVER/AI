"""Synthetic unified-analysis regressions, isolated from legacy global stubs."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def module(name, **values):
    result = types.ModuleType(name)
    result.__dict__.update(values)
    return result


def initialize_models():
    from sqlalchemy import JSON
    from sqlalchemy.orm import declarative_base
    from sqlalchemy.dialects.postgresql import JSONB, ARRAY
    base = declarative_base()
    with patch.dict(sys.modules, {
        "database": module("database", Base=base),
        "pgvector": module("pgvector"),
        "pgvector.sqlalchemy": module("pgvector.sqlalchemy", Vector=lambda size: JSON()),
    }):
        from models import database as models
    sys.modules["models.database"] = models
    for table in base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, (JSONB, ARRAY)):
                column.type = JSON()
    return base, models


def load_dispatcher(*, real_mq=False):
    import importlib.util
    normalizer = MagicMock()
    normalizer.IT_skills.return_value = (["Python"], ["Python"])
    keywords = MagicMock()
    keywords.forward.return_value = ["Python"]
    names = {
        "modules.embedding": {"Embedding": MagicMock()},
        "modules.evaluation": {"EvalModule": MagicMock()},
        "modules.extract": {"InterviewExtractionModule": MagicMock(), "SkillKeywordExtractionModule": keywords},
        "modules.hardfilter": {"HardFilter": MagicMock()},
        "modules.interview": {"Interview": MagicMock()},
        "modules.normalize": {"normalize": normalizer},
        "modules.search": {"SoftMatch": MagicMock()},
        "services.worker": {"calculate_culture_axis": MagicMock(), "calculate_culture_embedding": AsyncMock(),
                            "calculate_skill_embedding": MagicMock()},
    }
    if not real_mq:
        names["mq.producer"] = {"publish_event": AsyncMock()}
    with patch.dict(sys.modules, {name: module(name, **values) for name, values in names.items()}):
        spec = importlib.util.spec_from_file_location("wei12_dispatcher", ROOT / "mq/handlers/dispatcher.py")
        dispatcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dispatcher)
    return dispatcher


class AnalysisFixture(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.models = initialize_models()

    def setUp(self):
        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool
        from modules.portfolio_documents import document_from_text
        from services import applicant_analysis, portfolio
        self.analysis_service, self.portfolio = applicant_analysis, portfolio
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        event.listen(self.engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
        self.base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.factory()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.when = datetime(2026, 11, 12, tzinfo=timezone.utc)
        self.file = {"bucket": "synthetic-bucket", "key": "portfolios/한글+ %20%2520.pdf",
                     "file_name": "synthetic.pdf", "file_size": 1024, "version_id": "s3-test-version"}
        self.document = document_from_text("Synthetic Python project. " * 8, "pdf")
        self.extract = MagicMock(return_value=self.document)
        self.encoder = MagicMock(return_value=types.SimpleNamespace(tolist=lambda: [0.1, 0.2]))
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(applicant_analysis, "extract_s3_portfolio_document", self.extract))
        self.generator = MagicMock()
        self.generator.forward.return_value = {"project_title": "Synthetic project", "question": "Explain the implementation?",
                                               "purpose": "depth", "selection_reason": {}, "evidence": []}
        self.stack.enter_context(patch.object(portfolio, "DirectStarterQuestionPipeline", return_value=self.generator))
        self.dispatcher = load_dispatcher()
        self.dispatcher.Embedding.model.encode = self.encoder

    def request(self, version=1, *, portfolio=...):
        from models.event_queue import ApplicantAnalysisRequestedEvent
        data = {"applicant_id": 42, "submission_version": version, "applicant_name": f"Synthetic {version}",
                "educations": [], "experiences": [], "certifications": [],
                "essay": [{"id": 1, "question": "Experience?", "answer": "Synthetic Python experience"}]}
        if portfolio is ...:
            portfolio = {"portfolio_id": 12, "file": self.file}
        data["portfolio"] = portfolio
        return ApplicantAnalysisRequestedEvent(event_id=f"analysis-{version}", event_type="APPLICANT_ANALYSIS_REQUESTED",
            occurred_at=self.when + timedelta(seconds=version), data=data)

    async def handle(self, event=None):
        await self.dispatcher.handle_applicant_analysis(event or self.request(), self.db, object())

    def state(self):
        return self.db.query(self.models.ApplicantAnalysisState).populate_existing().one()

    async def checkpoint(self, event=None):
        event = event or self.request()
        await self.analysis_service.prepare_submission(self.db, event, "Synthetic profile", self.encoder)
        self.db.commit()


class AnalysisRegression(AnalysisFixture):
    async def test_one_request_downloads_analyzes_commits_and_only_emits_analysis_completed(self):
        async def publish(channel, event, routing_key):
            with self.factory() as other:
                state = other.query(self.models.ApplicantAnalysisState).one()
                self.assertEqual(state.completed_result, event.data.model_dump())
                self.assertEqual(other.query(self.models.PortfolioGroup).count(), 1)
            self.assertEqual(routing_key, "applicant.analysis.completed")
            self.assertEqual(event.correlation_id, "analysis-1")
            self.assertEqual(event.data.submission_version, 1)
        self.dispatcher.publish_event.side_effect = publish
        await self.handle()
        self.extract.assert_called_once_with(self.file["bucket"], self.file["key"], "s3-test-version")
        self.assertEqual(self.state().portfolio_status, "pdf")
        self.assertEqual(self.db.query(self.models.UserSkillKeyword).count(), 1)
        self.dispatcher.publish_event.assert_awaited_once()

    async def test_redelivery_reuses_completed_response_without_any_model_or_s3(self):
        await self.handle()
        ids = [g.id for g in self.db.query(self.models.PortfolioGroup).all()]
        self.extract.side_effect = AssertionError("Object already deleted")
        self.generator.forward.side_effect = AssertionError("Do not regenerate")
        await self.handle()
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(self.encoder.call_count, 1)
        self.assertEqual(self.dispatcher.SkillKeywordExtractionModule.forward.call_count, 2)
        self.assertEqual([g.id for g in self.db.query(self.models.PortfolioGroup).all()], ids)
        self.assertEqual(self.dispatcher.publish_event.await_count, 2)

    async def test_failure_after_checkpoint_reuses_document_on_retry(self):
        self.generator.forward.side_effect = RuntimeError("Synthetic provider failure")
        with self.assertRaises(RuntimeError):
            await self.handle()
        self.db.rollback()
        self.assertIsNone(self.state().completed_result)
        self.assertEqual(self.state().document, self.document)
        self.extract.side_effect = AssertionError("Object already deleted")
        self.generator.forward.side_effect = None
        await self.handle()
        self.assertEqual(self.extract.call_count, 1)
        self.assertIsNotNone(self.state().completed_result)

    async def test_publish_failure_reuses_complete_result_after_rollback(self):
        self.dispatcher.publish_event.side_effect = RuntimeError("Synthetic broker failure")
        with self.assertRaises(RuntimeError):
            await self.handle()
        self.db.rollback()
        self.assertIsNotNone(self.state().completed_result)
        self.dispatcher.publish_event.side_effect = None
        await self.handle()
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(self.generator.forward.call_count, 1)

    async def test_missing_or_broken_pdf_falls_back_and_is_not_retried(self):
        from modules.portfolio import PortfolioProcessingError
        self.extract.side_effect = PortfolioProcessingError("PRIVATE_PROVIDER_DETAILS")
        with self.assertLogs(self.analysis_service.logger, level="WARNING") as logs:
            await self.handle()
        self.assertNotIn("PRIVATE_PROVIDER_DETAILS", " ".join(logs.output))
        self.assertEqual(self.state().portfolio_status, "unavailable")
        self.assertIsNone(self.state().document)
        self.assertIsNotNone(self.state().completed_result)
        self.assertIsNone(self.db.query(self.models.PortfolioGroup).one().file_key)
        await self.handle()
        self.assertEqual(self.extract.call_count, 1)

    async def test_null_file_and_null_portfolio_need_no_download(self):
        for version, value in enumerate((None, {"portfolio_id": 12, "file": None}), start=1):
            await self.handle(self.request(version, portfolio=value))
            self.assertEqual(self.state().portfolio_status, "none")
        self.extract.assert_not_called()

    async def test_old_version_does_not_replace_new_result_or_emit_completion(self):
        await self.handle(self.request(2))
        await self.handle(self.request(1, portfolio=None))
        self.assertEqual(self.state().submission_version, 2)
        self.assertEqual(self.db.query(self.models.ApplicantProfile).one().applicant_name, "Synthetic 2")
        self.assertEqual(self.extract.call_count, 1)
        self.dispatcher.publish_event.assert_awaited_once()

    async def test_same_version_changed_input_is_rejected(self):
        await self.handle()
        with self.assertRaisesRegex(ValueError, "input changed"):
            await self.handle(self.request(portfolio=None))
        self.assertEqual(self.extract.call_count, 1)

    async def test_same_submission_new_envelope_reuses_result_and_correlates_reply(self):
        await self.handle()
        event = self.request()
        event.event_id = "duplicate-business-request"
        await self.handle(event)
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(self.dispatcher.publish_event.await_args.args[1].correlation_id, event.event_id)

    async def test_inflight_duplicate_uses_first_completed_result_without_mutating_tags(self):
        await self.checkpoint()
        from services.applicant_analysis import AnalysisCheckpoint
        for event_id in ("analysis-1", "duplicate-envelope"):
            with self.subTest(event_id=event_id):
                if self.state().completed_result is None:
                    await self.handle()
                tag_calls = self.dispatcher.SkillKeywordExtractionModule.forward.call_count
                old_ids = [row.id for row in self.db.query(self.models.PortfolioGroup).all()]
                self.dispatcher.normalize.IT_skills.return_value = (["Java"], ["Java"])
                event = self.request()
                event.event_id = event_id
                with patch.object(self.dispatcher, "prepare_submission", return_value=AnalysisCheckpoint()):
                    await self.handle(event)
                self.assertEqual(self.dispatcher.publish_event.await_args.args[1].data.skill_tags, ["Python"])
                self.assertEqual(self.dispatcher.SkillKeywordExtractionModule.forward.call_count, tag_calls)
                self.assertEqual([row.id for row in self.db.query(self.models.PortfolioGroup).all()], old_ids)
                self.assertEqual(self.state().completed_result["skill_tags"], ["Python"])

    async def test_new_version_expires_live_pool_but_preserves_interview_snapshot(self):
        await self.handle()
        self.db.add(self.models.InterviewSession(user_id=42, external_session_id="frozen",
            portfolio_context={"project_text": "Pinned original PDF"}))
        self.db.commit()
        await self.handle(self.request(2, portfolio=None))
        self.assertEqual(self.db.query(self.models.InterviewSession).one().portfolio_context,
                         {"project_text": "Pinned original PDF"})
        self.assertIsNone(self.db.query(self.models.PortfolioGroup).one().file_key)
        self.assertEqual(self.state().submission_version, 2)

    async def test_source_change_during_generation_is_rejected(self):
        await self.checkpoint()
        async def changed(*args):
            self.state().submission_version = 2
            self.db.flush()
        with patch.object(self.portfolio, "lock_applicant", side_effect=changed):
            with self.assertRaisesRegex(self.portfolio.PortfolioSelectionError, "Submission changed"):
                await self.portfolio.prepare_portfolio(self.db, 42, "analysis-1", "Synthetic profile", self.when,
                    expected_submission=(1, self.analysis_service.submission_fingerprint(self.request())))
        self.db.rollback()

    async def test_snapshot_version_is_checked_before_generation(self):
        await self.checkpoint()
        version = (1, self.analysis_service.submission_fingerprint(self.request()))
        await self.checkpoint(self.request(2, portfolio=None))
        with self.assertRaisesRegex(self.portfolio.PortfolioSelectionError, "Submission changed before"):
            await self.portfolio.prepare_portfolio(self.db, 42, "analysis-1", "Old profile", self.when,
                                                    expected_submission=version)
        self.generator.forward.assert_not_called()

    async def test_invalid_contract_is_rejected_and_profile_events_are_unbound(self):
        from models.event_queue import EventParser
        from pydantic import ValidationError
        from mq.queue import BINDING_KEYS
        self.assertNotIn("applicant.profile.changed", BINDING_KEYS)
        event = self.request().model_dump(mode="json")
        for data in ({"applicant_id": 42}, dict(event["data"], submission_version=0)):
            with self.assertRaises(ValidationError):
                EventParser.validate_python(dict(event, data=data))

    async def test_checkpoint_commit_failure_never_publishes(self):
        with patch.object(self.db, "commit", side_effect=RuntimeError("Synthetic DB failure")):
            with self.assertRaises(RuntimeError):
                await self.handle()
        self.db.rollback()
        self.dispatcher.publish_event.assert_not_awaited()
        self.assertEqual(self.db.query(self.models.ApplicantAnalysisState).count(), 0)


class DownloadRegression(unittest.TestCase):
    def test_raw_keys_and_optional_version_are_used_verbatim(self):
        from modules.portfolio import download_s3_portfolio_pdf
        for version in (None, "version+%20/"):
            client = MagicMock()
            body = MagicMock(wraps=BytesIO(b"%PDF-synthetic"))
            client.get_object.return_value = {"Body": body}
            with patch.dict(sys.modules, {"boto3": module("boto3", client=MagicMock(return_value=client)),
                "botocore.config": module("botocore.config", Config=MagicMock())}):
                download_s3_portfolio_pdf("synthetic-bucket", "portfolios/한글+ %20%2520.pdf", version)
            expected = {"Bucket": "synthetic-bucket", "Key": "portfolios/한글+ %20%2520.pdf"}
            if version is not None:
                expected["VersionId"] = version
            client.get_object.assert_called_once_with(**expected)
            client.close.assert_called_once()
            body.close.assert_called_once()


class IsolatedRegression(unittest.TestCase):
    def test_analysis_regressions(self):
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
            env=dict(os.environ, WEIVER_ANALYSIS_TEST_CHILD="1"), text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stderr, end="")


def load_tests(loader, tests, pattern):
    classes = (AnalysisRegression, DownloadRegression) if os.getenv("WEIVER_ANALYSIS_TEST_CHILD") == "1" else (IsolatedRegression,)
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
