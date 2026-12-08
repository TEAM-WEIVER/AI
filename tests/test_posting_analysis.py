"""POSTING_ANALYSIS_* contract and routing (WEI-16 ②)."""
from datetime import date, datetime, timedelta, timezone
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


class PostingAnalysisFixture(unittest.TestCase):
    _initialized = None

    @classmethod
    def setUpClass(cls):
        from test_applicant_analysis import initialize_models
        if PostingAnalysisFixture._initialized is None:
            PostingAnalysisFixture._initialized = initialize_models()
        cls.base, cls.models = PostingAnalysisFixture._initialized

    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool
        from test_applicant_analysis import load_dispatcher
        from services import posting_analysis
        self.service = posting_analysis
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.factory()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.when = datetime(2026, 12, 9, tzinfo=timezone.utc)
        self.dispatcher = load_dispatcher()

    def request(self, version=1, seconds=0, event_id="analysis-1", **data):
        from models.event_queue import EventParser
        body = request_body(submission_version=version, **data)
        body["event_id"] = event_id
        body["occurred_at"] = (self.when + timedelta(seconds=seconds)).isoformat()
        return EventParser.validate_json(json.dumps(body))

    def record(self, **overrides):
        record = {
            "jd_input_sha256": "j" * 64, "jd_status": "OK", "portfolio_status": "none", "portfolio_issue": None,
            "documents": {}, "coverage": [], "interview_focus": [], "portfolio_projects": [], "skill_tags": [],
            "completed_result": {"outcome": "SUCCEEDED", "marker": "first"}, "analyzer_version": "test#1",
        }
        record.update(overrides)
        return record

    def row(self):
        return self.db.query(self.models.PostingAnalysis).populate_existing().one()


class StorageRegression(PostingAnalysisFixture):
    def test_nothing_stored_means_analyze(self):
        self.assertEqual(self.service.find_stored(self.db, self.request()), self.service.StoredAnalysis())

    def test_same_version_same_content_replays(self):
        self.service.save_analysis(self.db, self.request(), self.record())
        found = self.service.find_stored(self.db, self.request(event_id="analysis-again", seconds=9))
        self.assertEqual(found.completed_result, self.record()["completed_result"])
        self.assertFalse(found.obsolete)
        self.assertEqual(self.row().request_event_id, "analysis-1")

    def test_lower_version_is_obsolete(self):
        self.service.save_analysis(self.db, self.request(version=2), self.record())
        old = self.request(version=1, event_id="late")
        self.assertTrue(self.service.find_stored(self.db, old).obsolete)
        self.assertIsNone(self.service.save_analysis(self.db, old, self.record(completed_result={"x": 1})))
        self.assertEqual((self.row().submission_version, self.row().completed_result["marker"]), (2, "first"))

    def test_same_version_other_content_is_a_conflict(self):
        from services.analysis_errors import SubmissionConflictError
        self.service.save_analysis(self.db, self.request(), self.record())
        changed = self.request(certifications=["다른 자격증"])
        with self.assertRaises(SubmissionConflictError):
            self.service.find_stored(self.db, changed)
        with self.assertRaises(SubmissionConflictError):
            self.service.save_analysis(self.db, changed, self.record())

    def test_other_applicant_is_a_conflict(self):
        from services.analysis_errors import SubmissionConflictError
        self.service.save_analysis(self.db, self.request(), self.record())
        with self.assertRaises(SubmissionConflictError):
            self.service.find_stored(self.db, self.request(applicant_id=7))

    def test_higher_version_replaces(self):
        self.service.save_analysis(self.db, self.request(), self.record())
        self.assertIsNone(self.service.find_stored(self.db, self.request(version=2)).completed_result)
        result = self.service.save_analysis(self.db, self.request(version=2, event_id="v2", seconds=5),
                                            self.record(completed_result={"marker": "second"}))
        self.assertEqual(result, {"marker": "second"})
        row = self.row()
        self.assertEqual((row.submission_version, row.request_event_id, row.completed_result),
                         (2, "v2", {"marker": "second"}))

    def test_concurrent_save_keeps_the_first(self):
        self.service.save_analysis(self.db, self.request(), self.record())
        again = self.service.save_analysis(self.db, self.request(event_id="b"),
                                           self.record(completed_result={"marker": "second"}))
        self.assertEqual(again, {"outcome": "SUCCEEDED", "marker": "first"})
        self.assertEqual(self.row().completed_result["marker"], "first")


class CoverageRules(unittest.TestCase):
    REQUIREMENTS = [
        {"requirement_id": "R1", "kind": "REQUIRED", "text": "Java 서버 개발", "skills": ["java"]},
        {"requirement_id": "P1", "kind": "PREFERRED", "text": "Kafka 운영", "skills": ["kafka"]},
    ]

    def data(self, **overrides):
        from models.event_queue import PostingAnalysisRequestedData
        return PostingAnalysisRequestedData.model_validate(request_body(**overrides)["data"])

    def units(self):
        return [{"id": uid, "text": f"text {uid}", "page": None} for uid in ("RS1", "RS2", "ES1", "PF1", "PF2")]

    def validate(self, raw, requirements=None):
        from modules.requirement_coverage import validate_coverage
        return validate_coverage(raw, requirements or self.REQUIREMENTS, self.units())

    def test_units_carry_source_prefixes_in_order(self):
        from modules.portfolio_documents import document_from_text
        from modules.requirement_coverage import build_units
        doc = document_from_text("프로젝트 A 진행\n프로젝트 B 진행", "pdf")
        units, truncated = build_units(self.data(), doc, today=date(2026, 12, 9))
        self.assertFalse(truncated)
        ids = [u["id"] for u in units]
        prefixes = [i[:2] for i in ids]
        self.assertEqual(prefixes, sorted(prefixes, key={"RS": 0, "ES": 1, "PF": 2}.get))
        self.assertEqual(set(prefixes), {"RS", "ES", "PF"})
        self.assertEqual(ids[0], "RS1")
        by_id = {u["id"]: u for u in units}
        self.assertEqual(by_id["RS1"]["text"], "학력: 가상대학교 컴퓨터공학 학사 졸업")
        self.assertEqual(by_id["RS2"]["text"], "경력: 회사 A · 백엔드 · 정규직 · 2021-03~현재 (5년 9개월)")
        self.assertEqual(by_id["RS3"]["text"], "주문 API 개발")
        self.assertEqual(by_id["RS4"]["text"], "자격증: 정보처리기사")
        self.assertEqual(by_id["RS5"]["text"], "수상: 사내 해커톤 우수상 (회사 A, 2022-11)")
        self.assertIsNone(by_id["RS1"]["page"])
        self.assertEqual(by_id["PF1"]["page"], 1)
        self.assertEqual(by_id["PF2"]["text"], "프로젝트 B 진행")

    def test_experience_period_is_computed_by_code(self):
        from modules.requirement_coverage import experience_period
        today = date(2026, 12, 9)
        self.assertEqual(experience_period("2021-03", None, today), "5년 9개월")
        self.assertEqual(experience_period("2019.01", "2021-01-31", today), "2년")
        self.assertEqual(experience_period("202605", "", today), "7개월")
        self.assertEqual(experience_period("2026-12", None, today), "1개월 미만")
        for start, end in (("미정", None), ("2021-13", None), ("2022-05", "2021-01"), ("2021-03", "재직중")):
            self.assertIsNone(experience_period(start, end, today))

    def test_unreadable_dates_keep_the_header_without_a_period(self):
        from modules.requirement_coverage import build_units
        data = self.data(experiences=[{"experience_name": "회사 A", "position_title": "백엔드",
                                       "employment_type": "정규직", "start_date": "미정", "end_date": None}])
        units, _ = build_units(data, None, today=date(2026, 12, 9))
        self.assertIn("경력: 회사 A · 백엔드 · 정규직 · 미정~현재", [u["text"] for u in units])

    def test_award_without_issuer_and_empty_education_parts(self):
        from modules.requirement_coverage import build_units
        data = self.data(awards=[{"id": 1, "award_name": "상", "issuer": None, "award_date": "2022-11"}],
            educations=[{"education_level": "학사", "school_name": "가상대학교", "major": None,
                         "graduation_status": "졸업"}])
        units, _ = build_units(data, None)
        texts = [u["text"] for u in units]
        self.assertIn("학력: 가상대학교 학사 졸업", texts)
        self.assertIn("수상: 상 (2022-11)", texts)
        self.assertFalse(any(u["id"].startswith("PF") for u in units))

    def test_long_portfolio_is_cut_from_the_end(self):
        from modules.portfolio_documents import document_from_text
        from modules.requirement_coverage import MAX_UNIT_CHARS, build_units
        full = "\n".join(f"포트폴리오 {i:05d} " + "가" * 30 for i in range(1700))
        doc = document_from_text(full[:69_000], "pdf")
        self.assertGreater(len(full), 70_000)
        units, truncated = build_units(self.data(), doc)
        self.assertTrue(truncated)
        self.assertLessEqual(sum(len(u["text"]) for u in units), MAX_UNIT_CHARS)
        prefixes = {u["id"][:2] for u in units}
        self.assertEqual(prefixes, {"RS", "ES", "PF"})
        self.assertEqual(sum(1 for u in units if u["id"][:2] == "RS"), 5)
        self.assertEqual(sum(1 for u in units if u["id"][:2] == "ES"), 1)

    def test_unknown_ids_are_dropped_and_unsupported_met_is_demoted(self):
        raw = [{"requirement_id": "R1", "status": "MET", "evidence_unit_ids": ["X9"]},
               {"requirement_id": "R9", "status": "MET", "evidence_unit_ids": ["RS1"]}]
        items = self.validate(raw)
        self.assertEqual([i["requirement_id"] for i in items], ["R1", "P1"])
        self.assertEqual(items[0]["status"], "NOT_EVIDENCED")
        self.assertEqual(items[0]["sources"], [])
        self.assertEqual(items[1]["status"], "NOT_EVIDENCED")
        self.assertEqual(items[0]["skills"], ["java"])

    def test_sources_follow_resume_essay_portfolio_order(self):
        raw = [{"requirement_id": "R1", "status": "MET", "evidence_unit_ids": ["PF2", "RS1", "ES1", "RS2", "RS1"],
                "note": "  근거 있음  "}]
        item = self.validate(raw)[0]
        self.assertEqual(item["sources"], ["RESUME", "ESSAY", "PORTFOLIO"])
        self.assertEqual(item["evidence_unit_ids"], ["PF2", "RS1", "ES1", "RS2"])
        self.assertEqual(item["evidence_quotes"], ["text PF2", "text RS1", "text ES1", "text RS2"])
        self.assertEqual(item["note"], "근거 있음")

    def test_not_evidenced_clears_evidence_and_bad_status_is_not_evidenced(self):
        raw = [{"requirement_id": "R1", "status": "NOT_EVIDENCED", "evidence_unit_ids": ["RS1"], "note": 5},
               {"requirement_id": "P1", "status": "maybe", "evidence_unit_ids": ["RS1"]},
               {"requirement_id": "P1", "status": "MET", "evidence_unit_ids": ["RS1"]}, "junk"]
        first, second = self.validate(raw)
        self.assertEqual((first["status"], first["evidence_unit_ids"], first["note"]), ("NOT_EVIDENCED", [], ""))
        self.assertEqual((second["status"], second["evidence_unit_ids"]), ("NOT_EVIDENCED", []))

    def test_unit_ids_are_stripped_not_case_folded(self):
        raw = [{"requirement_id": "R1", "status": "MET", "evidence_unit_ids": [" PF1 "]},
               {"requirement_id": "P1", "status": "MET", "evidence_unit_ids": ["pf1"]}]
        first, second = self.validate(raw)
        self.assertEqual((first["status"], first["evidence_unit_ids"]), ("MET", ["PF1"]))
        self.assertEqual(second["status"], "NOT_EVIDENCED")

    def test_requirement_id_is_not_accepted_as_evidence(self):
        raw = [{"requirement_id": "R1", "status": "MET", "evidence_unit_ids": ["R1"]}]
        item = self.validate(raw)[0]
        self.assertEqual((item["status"], item["evidence_unit_ids"], item["sources"]), ("NOT_EVIDENCED", [], []))

    def test_non_list_output_is_a_provider_error(self):
        from modules.requirement_coverage import CoverageJudgeError
        with self.assertRaises(CoverageJudgeError):
            self.validate({"R1": {"status": "MET"}})

    def test_no_units_skips_the_model(self):
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge
        predictor = MagicMock()
        items = CoverageJudge(predictor=predictor).judge(self.REQUIREMENTS, [])
        predictor.assert_not_called()
        self.assertEqual([i["status"] for i in items], ["NOT_EVIDENCED", "NOT_EVIDENCED"])
        self.assertEqual(CoverageJudge(predictor=predictor).judge([], self.units()), [])

    def test_judge_calls_once_and_wraps_errors(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge, CoverageJudgeError
        predictor = MagicMock(return_value=SimpleNamespace(coverage=[
            {"requirement_id": "R1", "status": "PARTIAL", "evidence_unit_ids": ["RS2"], "note": "일부"}]))
        judge = CoverageJudge(predictor=predictor)
        self.assertEqual(judge.version, "injected")
        items = judge.judge(self.REQUIREMENTS, self.units())
        predictor.assert_called_once()
        self.assertEqual(items[0]["status"], "PARTIAL")
        self.assertEqual(items[1]["status"], "NOT_EVIDENCED")
        failing = CoverageJudge(predictor=MagicMock(side_effect=RuntimeError("secret resume text")))
        with self.assertRaises(CoverageJudgeError) as ctx:
            failing.judge(self.REQUIREMENTS, self.units())
        self.assertNotIn("secret", str(ctx.exception))

    def test_judge_accepts_typed_entries(self):
        # The provider returns CoverageEntry objects, not dicts (a dict field made the model emit {}).
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge
        from signatures.posting_coverage import CoverageEntry
        predictor = MagicMock(return_value=SimpleNamespace(coverage=[
            CoverageEntry(requirement_id="R1", status="MET", evidence_unit_ids=["PF1", "RS2"], note="확인"),
            CoverageEntry(requirement_id="P1", status="MET", evidence_unit_ids=["ZZ9"], note="없는 id")]))
        items = CoverageJudge(predictor=predictor).judge(self.REQUIREMENTS, self.units())
        self.assertEqual(items[0]["status"], "MET")
        self.assertEqual(items[0]["sources"], ["RESUME", "PORTFOLIO"])
        self.assertEqual(items[0]["evidence_unit_ids"], ["PF1", "RS2"])
        self.assertEqual(items[1]["status"], "NOT_EVIDENCED")
        self.assertEqual(items[1]["sources"], [])

    def test_entry_parse_is_lenient_per_item(self):
        # A lowercase status, a missing note or null ids must parse, then be handled per item.
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge
        from signatures.posting_coverage import CoverageEntry
        odd = CoverageEntry.model_validate({"requirement_id": "R1", "status": "met", "evidence_unit_ids": None})
        good = CoverageEntry.model_validate(
            {"requirement_id": "P1", "status": "MET", "evidence_unit_ids": ["ES1"], "note": "확인"})
        predictor = MagicMock(return_value=SimpleNamespace(coverage=[odd, good]))
        items = CoverageJudge(predictor=predictor).judge(self.REQUIREMENTS, self.units())
        self.assertEqual(items[0]["status"], "NOT_EVIDENCED")
        self.assertEqual(items[0]["evidence_unit_ids"], [])
        self.assertEqual(items[1]["status"], "MET")
        self.assertEqual(items[1]["sources"], ["ESSAY"])

    def test_null_and_int_fields_do_not_fail_the_whole_judge_call(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge
        from signatures.posting_coverage import CoverageEntry
        entries = [CoverageEntry.model_validate(raw) for raw in (
            {"requirement_id": None, "status": "MET", "evidence_unit_ids": ["RS1"]},
            {"requirement_id": "R1", "status": None, "evidence_unit_ids": ["RS1"], "note": None},
            {"requirement_id": "P1", "status": "MET", "evidence_unit_ids": [3, " ES1 "], "note": None})]
        predictor = MagicMock(return_value=SimpleNamespace(coverage=entries))
        items = CoverageJudge(predictor=predictor).judge(self.REQUIREMENTS, self.units())
        self.assertEqual(items[0]["status"], "NOT_EVIDENCED")
        self.assertEqual(items[1]["status"], "MET")
        self.assertEqual(items[1]["evidence_unit_ids"], ["ES1"])
        self.assertEqual(items[1]["note"], "")

    def test_null_inside_the_evidence_list_is_dropped_per_item(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from modules.requirement_coverage import CoverageJudge
        from signatures.posting_coverage import CoverageEntry
        entries = [CoverageEntry.model_validate(
            {"requirement_id": "R1", "status": "MET", "evidence_unit_ids": [None, "RS1"]})]
        items = CoverageJudge(predictor=MagicMock(return_value=SimpleNamespace(coverage=entries))) \
            .judge(self.REQUIREMENTS, self.units())
        self.assertEqual(items[0]["status"], "MET")
        self.assertEqual(items[0]["evidence_unit_ids"], ["RS1"])

    def test_judge_version_follows_the_output_contract(self):
        from modules.requirement_coverage import contract_hash
        from signatures.posting_coverage import COVERAGE_DESC, CoverageEntry
        schema = CoverageEntry.model_json_schema()
        first = contract_hash("prompt", schema, COVERAGE_DESC)
        self.assertRegex(first, r"^[0-9a-f]{12}$")
        self.assertEqual(first, contract_hash("prompt", dict(reversed(list(schema.items()))), COVERAGE_DESC))
        self.assertNotEqual(first, contract_hash("prompt 2", schema, COVERAGE_DESC))
        self.assertNotEqual(first, contract_hash("prompt", {**schema, "extra": 1}, COVERAGE_DESC))
        self.assertNotEqual(first, contract_hash("prompt", schema, COVERAGE_DESC + "!"))

    def test_reply_keeps_only_contract_fields(self):
        from modules.requirement_coverage import coverage_reply
        items = self.validate([{"requirement_id": "R1", "status": "MET", "evidence_unit_ids": ["RS1"]}])
        reply = coverage_reply(items)
        self.assertEqual(set(reply[0]), {"requirement_id", "kind", "text", "status", "sources"})


class FocusRules(unittest.TestCase):
    @staticmethod
    def item(rid, kind, status, skills=(), evidence=(), quotes=()):
        return {"requirement_id": rid, "kind": kind, "text": f"{rid} text", "skills": list(skills),
                "status": status, "evidence_unit_ids": list(evidence), "evidence_quotes": list(quotes),
                "sources": [], "note": ""}

    @staticmethod
    def tech(*pairs):
        return [{"skill": skill, "level": level} for skill, level in pairs]

    def test_required_with_evidence_comes_first_then_unproven_required_then_preferred(self):
        from modules.posting_focus import interview_focus
        coverage = [
            self.item("R1", "REQUIRED", "NOT_EVIDENCED"),
            self.item("P1", "PREFERRED", "MET", evidence=["RS1"], quotes=["q"]),
            self.item("R2", "REQUIRED", "PARTIAL", evidence=["RS2"], quotes=["q2"]),
        ]
        focus = interview_focus(coverage, [], [])
        self.assertEqual([f["requirement_id"] for f in focus], ["R2", "R1", "P1"])
        self.assertEqual([f["mode"] for f in focus], ["DEEPEN", "PROBE", "DEEPEN"])
        self.assertEqual(set(focus[0]), {"requirement_id", "kind", "text", "status", "mode", "skills", "evidence_quotes"})
        self.assertEqual(focus[0]["evidence_quotes"], ["q2"])

    def test_posting_without_required_puts_preferred_then_mentioned_first(self):
        from modules.posting_focus import interview_focus
        coverage = [
            self.item("P1", "PREFERRED", "NOT_EVIDENCED"),
            self.item("P2", "PREFERRED", "MET", evidence=["RS1"], quotes=["q"]),
        ]
        focus = interview_focus(coverage, self.tech(("Docker", "MENTIONED")), ["docker"])
        self.assertEqual([f["requirement_id"] for f in focus], ["P2", "P1", None])
        self.assertEqual(focus[2], {"requirement_id": None, "kind": "MENTIONED", "text": "Docker", "status": None,
                                    "mode": "DEEPEN", "skills": ["Docker"], "evidence_quotes": []})

    def test_mentioned_skill_needs_document_evidence_and_is_not_duplicated(self):
        from modules.posting_focus import interview_focus
        coverage = [self.item("R1", "REQUIRED", "MET", skills=["Spring"], evidence=["RS1"], quotes=["q"])]
        tech = self.tech(("AWS", "MENTIONED"), ("Spring", "MENTIONED"), ("Docker", "MENTIONED"))
        focus = interview_focus(coverage, tech, ["aws", "spring"])
        mentioned = [f for f in focus if f["kind"] == "MENTIONED"]
        self.assertEqual([f["text"] for f in mentioned], ["AWS"])

    def test_focus_does_not_mutate_input_and_copies_skills(self):
        from modules.posting_focus import interview_focus
        coverage = [self.item("R1", "REQUIRED", "MET", skills=["Java"], evidence=["RS1"], quotes=["q"])]
        focus = interview_focus(coverage, [], [])
        focus[0]["skills"].append("x")
        self.assertEqual(coverage[0]["skills"], ["Java"])

    @staticmethod
    def project(pid, pages, content=""):
        return {"id": pid, "kind": "PROJECT", "title": pid, "content": content, "source_pages": pages,
                "source_kind": "PORTFOLIO", "relevance": 0, "starter": {}}

    UNITS = [{"id": "PF1", "text": "a", "page": 1}, {"id": "PF2", "text": "b", "page": 2},
             {"id": "RS1", "text": "c", "page": None}]

    def test_project_with_required_evidence_ranks_first(self):
        from modules.posting_focus import rank_projects
        projects = [self.project("A", [1]), self.project("B", [2])]
        coverage = [self.item("R1", "REQUIRED", "MET", evidence=["PF2", "RS1"], quotes=["q"])]
        ranked = rank_projects(projects, coverage, [], self.UNITS)
        self.assertEqual([(p["id"], p["relevance"]) for p in ranked], [("B", 3), ("A", 0)])
        self.assertEqual(projects[0]["relevance"], 0)
        self.assertIsNot(ranked[0], projects[1])

    def test_ties_keep_the_original_order(self):
        from modules.posting_focus import rank_projects
        projects = [self.project("A", [1]), self.project("B", [2]), self.project("C", [3])]
        ranked = rank_projects(projects, [], [], self.UNITS)
        self.assertEqual([p["id"] for p in ranked], ["A", "B", "C"])

    def test_mentioned_skill_in_content_and_weights_add_up(self):
        from modules.posting_focus import rank_projects
        projects = [self.project("A", [1], "Built with DOCKER"), self.project("B", [2])]
        coverage = [
            self.item("R1", "REQUIRED", "PARTIAL", evidence=["PF2"], quotes=["q"]),
            self.item("P1", "PREFERRED", "MET", evidence=["PF2", "PF1"], quotes=["q"]),
            self.item("R2", "REQUIRED", "NOT_EVIDENCED"),
        ]
        ranked = rank_projects(projects, coverage, self.tech(("Docker", "MENTIONED")), self.UNITS)
        self.assertEqual([(p["id"], p["relevance"]) for p in ranked], [("B", 5), ("A", 3)])


class ServiceRegression(PostingAnalysisFixture):
    def jd_event(self, event):
        return self.service.jd_request(event)

    def fake_analyzer(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from test_posting_jd_analysis import analysis
        return SimpleNamespace(analyze=MagicMock(return_value=analysis()), version="jd#1")

    def resolve(self, event):
        import asyncio
        return asyncio.run(self.service.resolve_jd(self.db, event))

    def jd_row(self):
        return self.db.query(self.models.PostingJdAnalysis).populate_existing().one()

    def store_jd(self, event, text=None):
        from services import posting_jd_analysis
        from test_posting_jd_analysis import analysis
        jd_event = self.jd_event(event)
        posting_jd_analysis.save_result(self.db, jd_event, analysis(), "jd#1")
        self.db.commit()

    def test_stored_jd_is_reused_without_the_model(self):
        from unittest.mock import patch
        from services import posting_jd_analysis
        self.store_jd(self.request())
        analyzer = self.fake_analyzer()
        with patch.object(posting_jd_analysis, "_analyzer", analyzer):
            result = self.resolve(self.request(event_id="analysis-2", seconds=5))
        self.assertEqual([r["requirement_id"] for r in result["requirements"]], ["R1", "P1", "R2"])
        analyzer.analyze.assert_not_called()

    def test_missing_jd_is_analyzed_and_stored_without_a_reply(self):
        from unittest.mock import patch
        from services import posting_jd_analysis
        analyzer = self.fake_analyzer()
        with patch.object(posting_jd_analysis, "_analyzer", analyzer), \
                patch.object(self.dispatcher, "publish_event") as publish:
            result = self.resolve(self.request())
        analyzer.analyze.assert_called_once()
        self.assertEqual(result["jd_status"], "OK")
        self.assertEqual(self.jd_row().request_event_id, "analysis-1")
        publish.assert_not_called()

    def test_newer_jd_edit_is_left_alone(self):
        from unittest.mock import patch
        from services import posting_jd_analysis
        newer = self.request(seconds=100, event_id="edit", posting={
            "company_name": "회사 B", "position_name": "백엔드 개발자", "description": "나중에 고친 원문"})
        self.store_jd(newer)
        before = self.jd_row().input_sha256
        analyzer = self.fake_analyzer()
        with patch.object(posting_jd_analysis, "_analyzer", analyzer):
            result = self.resolve(self.request())
        analyzer.analyze.assert_called_once()
        self.assertEqual(result["jd_status"], "OK")
        self.assertEqual(self.jd_row().input_sha256, before)
        self.assertEqual(self.jd_row().request_event_id, "edit")

    def test_jd_owned_by_another_applicant_is_a_conflict(self):
        from services.analysis_errors import SubmissionConflictError
        self.store_jd(self.request(applicant_id=7))
        with self.assertRaises(SubmissionConflictError):
            self.resolve(self.request())

    def test_profile_document_becomes_one_project_with_a_starter(self):
        from unittest.mock import MagicMock, patch
        from modules.portfolio_documents import document_from_text
        question = {"project_title": "주문 시스템", "question": "주문 API에서 맡은 일은 무엇인가요?",
                    "purpose": "depth", "evidence": [{"page": 1}],
                    "selection_reason": {"project_reference": {"kind": "source_name"}}}
        starters = MagicMock()
        starters.forward.return_value = question
        document = document_from_text("주문 API를 개발했습니다.", "profile")
        with patch.object(self.service, "_starters", starters):
            projects = self.service.generate_portfolio_projects(document)
        self.assertEqual(len(projects), 1)
        project = projects[0]
        self.assertEqual((project["source_kind"], project["title"], project["source_pages"]),
                         ("profile", "주문 시스템", [1]))
        self.assertNotEqual(project["id"], project["starter"]["id"])
        self.assertEqual(project["relevance"], 0)
        self.assertEqual(project["starter"]["question"], question["question"])

    def test_project_without_a_question_is_skipped(self):
        from unittest.mock import MagicMock, patch
        from modules.portfolio_documents import document_from_text
        starters = MagicMock()
        starters.forward.return_value = {}
        with patch.object(self.service, "_starters", starters):
            self.assertEqual(self.service.generate_portfolio_projects(
                document_from_text("주문 API를 개발했습니다.", "profile")), [])

    def test_starter_failure_is_tagged(self):
        from unittest.mock import MagicMock, patch
        from modules.portfolio_documents import document_from_text
        from modules.portfolio_starters import StarterGenerationError
        starters = MagicMock()
        starters.forward.side_effect = StarterGenerationError("x")
        with patch.object(self.service, "_starters", starters):
            with self.assertRaises(StarterGenerationError) as caught:
                self.service.generate_portfolio_projects(document_from_text("주문 API를 개발했습니다.", "profile"))
        self.assertEqual((caught.exception.analysis_stage, caught.exception.analysis_code),
                         ("PORTFOLIO_ANALYSIS", "LLM_UNAVAILABLE"))

    def test_judge_failure_is_tagged(self):
        from unittest.mock import MagicMock, patch
        from modules.requirement_coverage import CoverageJudgeError
        judge = MagicMock(version="j#1")
        judge.judge.side_effect = CoverageJudgeError("x")
        with patch.object(self.service, "_judge", judge):
            with self.assertRaises(CoverageJudgeError) as caught:
                self.service.judge_coverage([{"requirement_id": "R1"}], [])
        self.assertEqual((caught.exception.analysis_stage, caught.exception.analysis_code),
                         ("ANALYSIS", "LLM_UNAVAILABLE"))

    def test_judge_returns_items_and_version(self):
        from unittest.mock import MagicMock, patch
        judge = MagicMock(version="j#1")
        judge.judge.return_value = [{"requirement_id": "R1"}]
        with patch.object(self.service, "_judge", judge):
            self.assertEqual(self.service.judge_coverage([{"requirement_id": "R1"}], []),
                             ([{"requirement_id": "R1"}], "j#1"))

    def test_record_carries_the_reply_and_the_documents(self):
        from modules.portfolio_starters import DIRECT_PROMPT_VERSION
        event = self.request()
        item = {"requirement_id": "R1", "kind": "REQUIRED", "text": "t", "skills": [], "status": "MET",
                "evidence_unit_ids": ["RS1"], "evidence_quotes": ["q"], "sources": ["RESUME"], "note": ""}
        jd = {"jd_status": "OK", "job": "DEVELOPER", "role": "BACKEND"}
        record = self.service.analysis_record(
            event, jd=jd, units_truncated=False, coverage=[item], judge_version="j#1", focus=[], projects=[],
            skill_tags=["java"], portfolio_status="none", portfolio_issue=None, profile_text="소개")
        self.assertEqual(set(record), set(self.service.RECORD_KEYS))
        result = record["completed_result"]
        self.assertEqual((result["outcome"], result["job"], result["role"], result["jd_status"]),
                         ("SUCCEEDED", "DEVELOPER", "BACKEND", "OK"))
        self.assertEqual(result["requirement_coverage"],
                         [{"requirement_id": "R1", "kind": "REQUIRED", "text": "t", "status": "MET",
                           "sources": ["RESUME"]}])
        self.assertEqual(record["coverage"], {"items": [item], "truncated": False, "judge_version": "j#1"})
        self.assertEqual(record["analyzer_version"], f"j#1+{DIRECT_PROMPT_VERSION}"[:120])
        self.assertEqual(record["documents"]["essay"], [{"question": "지원 동기",
                                                          "answer": "서버 개발 경험을 살려 기여하고 싶습니다."}])
        self.assertIsNone(record["documents"]["portfolio_file"])
        self.assertEqual(record["documents"]["profile_text"], "소개")
        from models.event_queue import PostingAnalysisCompletedData
        PostingAnalysisCompletedData.model_validate(result)


STARTER = {"project_title": "주문 시스템", "question": "주문 API에서 맡은 일은 무엇인가요?", "purpose": "depth",
           "evidence": [{"page": 1}], "selection_reason": {"project_reference": {"kind": "source_name"}}}
# The fake judge's verdicts: R1 rests on a resume line and portfolio page 2, R2 on portfolio page 2 only.
VERDICTS = (("R1", "MET", ("RS2", "PF2")), ("R2", "PARTIAL", ("PF2",)))


def judged(verdicts=VERDICTS):
    from types import SimpleNamespace
    return SimpleNamespace(coverage=[{"requirement_id": rid, "status": status, "evidence_unit_ids": list(ids),
                                      "note": "판정 메모"} for rid, status, ids in verdicts])


def pdf_document():
    pages = [{"page": n, "cleaned": text, "selected": "text", "geometry": [], "height": 1000, "links": [],
              "warnings": []} for n, text in ((1, "사내 위키 정리 프로젝트"), (2, "결제 시스템 RDBMS 설계와 Spring 개발"))]
    return {"status": "ok", "sha256": "d" * 64, "pages": pages, "full_text": "\n".join(p["cleaned"] for p in pages),
            "source_kind": "pdf", "warnings": []}


def project(pages):
    """build_projects output shape for one project group."""
    return {"key": f"g{pages[0]}", "kind": "project", "title": "", "candidate_title": None, "identity": "",
            "pages": [{"page": n, "text": f"page {n}", "mixed": False} for n in pages],
            "text": f"프로젝트 페이지 {pages}", "warnings": []}


class HandlerFixture(PostingAnalysisFixture, unittest.IsolatedAsyncioTestCase):
    """Runs handle_posting_analysis with a fake ① analyzer, judge, starter generator and PDF download."""

    def setUp(self):
        super().setUp()
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, MagicMock, patch
        from modules.requirement_coverage import CoverageJudge
        from services import posting_jd_analysis
        from test_posting_jd_analysis import analysis
        self.analyzer = SimpleNamespace(analyze=MagicMock(return_value=analysis()), version="jd#1")
        self.predictor = MagicMock(return_value=judged())
        self.starters = SimpleNamespace(forward=MagicMock(return_value=STARTER))
        for target, name, value in ((posting_jd_analysis, "_analyzer", self.analyzer),
                                    (self.service, "_judge", CoverageJudge(predictor=self.predictor)),
                                    (self.service, "_starters", self.starters)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.extract = AsyncMock(return_value=("none", None, None))
        self.dispatcher.extract_submission_document = self.extract

    def with_pdf(self):
        from unittest.mock import patch
        self.extract.return_value = ("pdf", pdf_document(), None)
        patcher = patch.object(self.service, "build_projects", return_value=[project([1]), project([2])])
        patcher.start()
        self.addCleanup(patcher.stop)

    async def handle(self, event=None):
        await self.dispatcher.handle_posting_analysis(event or self.request(), self.db, object())

    def published(self):
        call = self.dispatcher.publish_event.await_args
        return call.args[1], call.kwargs["routing_key"]


class HandlerRegression(HandlerFixture):
    async def test_first_request_stores_commits_then_replies(self):
        self.with_pdf()
        checks = []

        async def publish(channel, event, routing_key):
            checks.append(self.db.in_transaction())
            with self.factory() as other:
                stored = other.query(self.models.PostingAnalysis).one()
                checks.append(stored.completed_result == event.data.model_dump(mode="json"))
        self.dispatcher.publish_event.side_effect = publish
        await self.handle()
        self.assertEqual(checks, [False, True])
        sent, routing_key = self.published()
        self.assertEqual(routing_key, "posting.analysis.completed")
        self.assertEqual(sent.correlation_id, "analysis-1")
        self.assertNotEqual(sent.event_id, "analysis-1")
        data = sent.data
        self.assertEqual(data.requirement_coverage[0].model_dump(), {
            "requirement_id": "R1", "kind": "REQUIRED", "text": "Java/Spring 서버 개발 3년 이상",
            "status": "MET", "sources": ["RESUME", "PORTFOLIO"]})
        self.assertEqual([c.status for c in data.requirement_coverage], ["MET", "NOT_EVIDENCED", "PARTIAL"])
        self.assertEqual((data.outcome, data.error, data.jd_status, data.job, data.role, data.portfolio_status,
                          data.portfolio_issue, data.skill_tags),
                         ("SUCCEEDED", None, "OK", "DEVELOPER", "BACKEND", "pdf", None, ["Python"]))
        body = sent.model_dump_json()
        for private in ("evidence_unit_ids", "note", "판정 메모", "주문 API 개발", "서버 개발 경험을 살려", "RDBMS 설계와"):
            self.assertNotIn(private, body)
        row = self.row()
        self.assertEqual((row.applicant_id, row.submission_version, row.request_event_id, row.portfolio_status),
                         (42, 1, "analysis-1", "pdf"))
        self.assertEqual(row.coverage["items"][0]["evidence_unit_ids"], ["RS2", "PF2"])

    async def test_insufficient_posting_skips_the_judge_but_keeps_starters(self):
        from test_posting_jd_analysis import analysis
        self.analyzer.analyze.return_value = analysis("INSUFFICIENT")
        await self.handle()
        self.predictor.assert_not_called()
        self.starters.forward.assert_called_once()
        sent, _ = self.published()
        self.assertEqual((sent.data.outcome, sent.data.jd_status, sent.data.requirement_coverage),
                         ("SUCCEEDED", "INSUFFICIENT", []))
        row = self.row()
        self.assertEqual((row.coverage["items"], row.coverage["judge_version"]), ([], "skipped"))
        self.assertEqual(len(row.portfolio_projects), 1)

    async def test_redelivery_replays_without_any_model(self):
        await self.handle()
        first, _ = self.published()
        await self.handle(self.request(event_id="analysis-1-again", seconds=5))
        second, _ = self.published()
        self.analyzer.analyze.assert_called_once()
        self.predictor.assert_called_once()
        self.starters.forward.assert_called_once()
        self.extract.assert_awaited_once()
        self.assertEqual(second.data, first.data)
        self.assertEqual(second.correlation_id, "analysis-1-again")
        self.assertEqual(self.row().request_event_id, "analysis-1")

    async def test_older_version_is_dropped_without_a_reply(self):
        await self.handle(self.request(version=2, event_id="v2", seconds=10))
        self.dispatcher.publish_event.reset_mock()
        await self.handle(self.request(version=1, event_id="v1"))
        self.dispatcher.publish_event.assert_not_awaited()
        self.analyzer.analyze.assert_called_once()
        self.predictor.assert_called_once()
        self.assertEqual((self.row().submission_version, self.row().request_event_id), (2, "v2"))

    async def test_same_version_with_other_content_is_a_conflict(self):
        from services.analysis_errors import SubmissionConflictError
        await self.handle()
        self.dispatcher.publish_event.reset_mock()
        with self.assertRaises(SubmissionConflictError):
            await self.handle(self.request(event_id="other", certifications=["다른 자격증"]))
        self.dispatcher.publish_event.assert_not_awaited()
        self.predictor.assert_called_once()

    async def test_applicant_level_tables_stay_untouched(self):
        self.with_pdf()
        await self.handle()
        self.assertEqual(self.db.query(self.models.PostingAnalysis).count(), 1)
        for model in (self.models.ApplicantProfile, self.models.PortfolioGroup,
                      self.models.PortfolioStarterQuestion, self.models.UserSkillKeyword,
                      self.models.ApplicantAnalysisState):
            self.assertEqual(self.db.query(model).count(), 0, model.__name__)

    async def test_without_pdf_starters_come_from_the_resume(self):
        await self.handle()
        sent, _ = self.published()
        self.assertEqual((sent.data.portfolio_status, sent.data.portfolio_issue), ("none", None))
        projects = self.row().portfolio_projects
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0]["source_kind"], "profile")
        self.assertIn("주문 API 개발", projects[0]["content"])
        self.assertEqual(projects[0]["starter"]["question"], STARTER["question"])
        # One extraction turn: the essay with the awards appended; no portfolio turn without a PDF.
        forward = self.dispatcher.SkillKeywordExtractionModule.forward
        forward.assert_called_once()
        self.assertIn("[수상 이력]\n사내 해커톤 우수상", forward.call_args.kwargs["answer"])

    async def test_empty_submission_succeeds_with_nothing_evidenced(self):
        from unittest.mock import MagicMock, patch
        from modules.portfolio_starters import DirectStarterQuestionPipeline
        generator = MagicMock()
        with patch.object(self.service, "_starters", DirectStarterQuestionPipeline(generator=generator)):
            await self.handle(self.request(educations=[], experiences=[], certifications=[], awards=[], essay=[]))
        sent, _ = self.published()
        self.assertEqual(sent.data.outcome, "SUCCEEDED")
        self.assertEqual([c.status for c in sent.data.requirement_coverage], ["NOT_EVIDENCED"] * 3)
        self.assertEqual(self.row().portfolio_projects, [])
        self.predictor.assert_not_called()
        generator.assert_not_called()

    async def test_unreadable_pdf_reports_the_issue_and_uses_the_resume(self):
        self.extract.return_value = ("unavailable", None, "encrypted")
        await self.handle()
        sent, _ = self.published()
        self.assertEqual((sent.data.outcome, sent.data.portfolio_status, sent.data.portfolio_issue),
                         ("SUCCEEDED", "unavailable", "encrypted"))
        row = self.row()
        self.assertEqual((row.portfolio_status, row.portfolio_issue), ("unavailable", "encrypted"))
        self.assertEqual(row.portfolio_projects[0]["source_kind"], "profile")

    async def test_projects_with_required_evidence_come_first(self):
        self.with_pdf()
        await self.handle()
        projects = self.row().portfolio_projects
        self.assertEqual([p["source_pages"] for p in projects], [[2], [1]])
        self.assertGreater(projects[0]["relevance"], projects[1]["relevance"])
        self.assertEqual(self.starters.forward.call_count, 2)
        # With a PDF, the project texts are a second extraction turn.
        forward = self.dispatcher.SkillKeywordExtractionModule.forward
        self.assertEqual(forward.call_count, 2)
        self.assertEqual(forward.call_args.kwargs["answer"], "프로젝트 페이지 [1]\n\n프로젝트 페이지 [2]")

    async def test_interview_focus_is_stored_in_priority_order(self):
        self.with_pdf()
        self.dispatcher.normalize.IT_skills.return_value = (["AWS"], ["AWS"])
        await self.handle()
        focus = self.row().interview_focus
        self.assertEqual([(f["requirement_id"], f["mode"]) for f in focus],
                         [("R1", "DEEPEN"), ("R2", "DEEPEN"), ("P1", "PROBE"), (None, "DEEPEN")])
        self.assertEqual((focus[3]["kind"], focus[3]["text"]), ("MENTIONED", "AWS"))
        self.assertEqual(self.row().skill_tags, ["AWS"])

    async def test_related_tag_expansion_is_not_document_evidence_for_focus(self):
        self.with_pdf()
        # AWS appears only among the searchable (related) tags, not in the user-provided ones.
        self.dispatcher.normalize.IT_skills.return_value = (["Python"], ["Python", "AWS"])
        await self.handle()
        self.assertNotIn("MENTIONED", [f["kind"] for f in self.row().interview_focus])
        self.assertEqual(self.row().skill_tags, ["Python", "AWS"])


class FailureRegression(HandlerFixture):
    async def fail(self):
        event = self.request()
        with self.assertRaises(Exception) as caught:
            await self.handle(event)
        self.db.rollback()
        self.dispatcher.publish_event.reset_mock()
        await self.dispatcher.publish_analysis_failure(event.model_dump_json(), caught.exception, object())
        sent, routing_key = self.published()
        self.assertEqual(routing_key, "posting.analysis.completed")
        self.assertEqual((sent.correlation_id, sent.data.outcome, sent.data.submission_version, sent.data.jd_status,
                          sent.data.requirement_coverage), (event.event_id, "FAILED", 1, None, []))
        self.assertEqual(str(sent.data.posting_public_id), POSTING_ID)
        self.assertEqual(self.db.query(self.models.PostingAnalysis).count(), 0)
        return sent.data.error.stage, sent.data.error.code

    async def test_s3_failure(self):
        from modules.portfolio import PortfolioDownloadError
        self.extract.side_effect = PortfolioDownloadError("Synthetic S3 outage")
        self.assertEqual(await self.fail(), ("PORTFOLIO_DOWNLOAD", "S3_DOWNLOAD_FAILED"))

    async def test_jd_analyzer_failure(self):
        from modules.jd_analysis import JdAnalysisError
        self.analyzer.analyze.side_effect = JdAnalysisError("Synthetic provider failure")
        self.assertEqual(await self.fail(), ("JD_ANALYSIS", "LLM_UNAVAILABLE"))

    async def test_judge_failure(self):
        self.predictor.side_effect = RuntimeError("Synthetic provider failure")
        self.assertEqual(await self.fail(), ("ANALYSIS", "LLM_UNAVAILABLE"))

    async def test_starter_failure(self):
        from modules.portfolio_starters import StarterGenerationError
        self.starters.forward.side_effect = StarterGenerationError("Synthetic provider failure")
        self.assertEqual(await self.fail(), ("PORTFOLIO_ANALYSIS", "LLM_UNAVAILABLE"))

    async def test_database_failure(self):
        from unittest.mock import patch
        from sqlalchemy.exc import OperationalError
        with patch.object(self.service, "save_analysis", side_effect=OperationalError("Synthetic", {}, Exception())):
            self.assertEqual(await self.fail(), ("PROFILE_SAVE", "DB_ERROR"))

    async def test_stage_outside_the_contract_is_analysis(self):
        error = RuntimeError("synthetic")
        error.analysis_stage, error.analysis_code = "MATCHING", "SOMETHING_ELSE"
        await self.dispatcher.publish_analysis_failure(self.request().model_dump_json(), error, object())
        sent, _ = self.published()
        self.assertEqual((sent.data.error.stage, sent.data.error.code), ("ANALYSIS", "INTERNAL"))

    async def test_a_retry_after_failure_analyzes_again(self):
        self.predictor.side_effect = [RuntimeError("Synthetic provider failure"), judged()]
        with self.assertRaises(Exception):
            await self.handle()
        self.db.rollback()
        self.assertEqual(self.db.query(self.models.PostingAnalysis).count(), 0)
        await self.handle()
        sent, _ = self.published()
        self.assertEqual(sent.data.outcome, "SUCCEEDED")
        self.assertEqual(self.predictor.call_count, 2)
        self.analyzer.analyze.assert_called_once()
        self.assertEqual(self.row().completed_result["outcome"], "SUCCEEDED")


# Parent-process classes run in the normal suite; classes that replace models.database run in the child.
PARENT_CLASSES = (ContractRegression, RoutingRegression, CoverageRules, FocusRules, IsolatedRegression)
CHILD_CLASSES = (StorageRegression, ServiceRegression, HandlerRegression, FailureRegression)


def load_tests(loader, tests, pattern):
    classes = CHILD_CLASSES if os.getenv(CHILD_ENV) == "1" else PARENT_CLASSES
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
