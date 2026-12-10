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

from test_posting_analysis import POSTING_ID, PostingAnalysisFixture  # noqa: E402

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

    def test_non_v4_posting_id_parses_for_both_requests(self):
        from pydantic import ValidationError
        for value in ("01890a5d-ac96-774b-bcce-b302099a8057", "c232ab00-9414-11ec-b3c8-9f6bdeced846"):
            with self.subTest(value=value):
                self.assertEqual(str(parse(question_body(posting_public_id=value)).data.posting_public_id), value)
                self.assertEqual(str(parse(report_body(posting_public_id=value)).data.posting_public_id), value)
        with self.assertRaises(ValidationError):
            parse(report_body(posting_public_id="not-a-uuid"))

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


def posting_project(number, title, **changes):
    """A ② portfolio_projects item whose starter passes eligible_candidates."""
    quote = f"{title} 팀에서 Redis 캐시를 사용했습니다. 제 역할은 조회 API 구현이었습니다."
    source_id = f"p{number:03d}_s001"
    project = {"id": f"project-{number}", "kind": "project", "title": title,
               "content": f"앞 문맥: 조회 기능입니다.\n{quote}\n뒤 문맥: 팀원 작업은 따로 설명합니다.",
               "source_pages": [number], "source_kind": "pdf", "relevance": 10 - number,
               "starter": {"id": f"starter-{number}", "question": f"「{title}」 프로젝트에서 맡은 부분은 무엇인가요?",
                           "purpose": "depth", "evidence": [{"source_id": source_id, "page": number, "quote": quote}],
                           "selection_reason": {"question_intent": "role_clarification", "usage_scope": "team_used",
                                                "project_reference": {"kind": "source_name", "label": title,
                                                                      "source_ids": [source_id]}}}}
    project.update(changes)
    return project


FIRST_PROJECT_STARTER_ID = "starter-1"
NO_PORTFOLIO_PLAN = {"starters": [], "selection": {"candidate_ids": [], "strategy": "no_valid_portfolio"}}


class PinningFixture(PostingAnalysisFixture, unittest.IsolatedAsyncioTestCase):
    """Applicant 42 with ② / ① rows and a fake portfolio planner."""

    def setUp(self):
        super().setUp()
        from unittest.mock import MagicMock, patch
        from services import portfolio
        self.portfolio = portfolio
        self.planner = MagicMock()
        self.planner.return_value.forward.return_value = NO_PORTFOLIO_PLAN
        patcher = patch.object(portfolio, "PortfolioQuestionPlanner", self.planner)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db.add(self.models.ApplicantProfile(applicant_id=42, educations=[], experiences=[], certifications=[],
                                                 essays=[], awards=[]))
        self.db.commit()

    def save_posting(self, version=1, applicant_id=42, profile_text="공고별 서류", projects=None, jd_status="OK",
                     focus=None, role="BACKEND"):
        sources = {"R1": ["RESUME", "PORTFOLIO"], "R2": ["RESUME"], "R3": [], "P1": ["RESUME"], "P2": []}
        focus = TopicRules.F if focus is None else focus
        record = self.record(
            jd_status=jd_status, portfolio_status="pdf", documents={"profile_text": profile_text},
            coverage={"items": [{"requirement_id": rid, "sources": src} for rid, src in sources.items()],
                      "truncated": False, "judge_version": "judge#1"},
            interview_focus=focus,
            portfolio_projects=[posting_project(1, "Aurora"), posting_project(2, "Borealis")]
            if projects is None else projects,
            completed_result={"outcome": "SUCCEEDED", "job": "DEVELOPER", "role": role,
                              "submission_version": version, "jd_status": jd_status})
        event = self.request(version=version, event_id=f"analysis-{version}", seconds=version,
                             applicant_id=applicant_id)
        self.service.save_analysis(self.db, event, record)
        self.db.commit()

    def save_jd(self, applicant_id=42):
        from services import posting_jd_analysis
        from test_posting_jd_analysis import analysis
        event = self.service.jd_request(self.request(applicant_id=applicant_id))
        posting_jd_analysis.save_result(self.db, event, analysis(), "jd#1")
        self.db.commit()

    async def prepare(self, posting_public_id=POSTING_ID, *, request=True):
        from services.posting_interview import PostingRequest
        posting_request = PostingRequest(posting_public_id) if request else None
        context = await self.portfolio.prepare_interview_context(
            self.db, 42, SESSION_ID, "지원자 서류", role="요청 직무", job="요청 직군", posting_request=posting_request)
        self.db.commit()
        return context

    def stored_snapshot(self):
        with self.factory() as other:
            return other.query(self.models.InterviewSession).one().portfolio_context


class PinningRegression(PinningFixture):
    """prepare_interview_context picks ② → ① → applicant input on the first question and pins it."""

    async def test_posting_analysis_is_pinned_with_its_documents_and_topics(self):
        self.save_posting()
        with self.assertLogs("services.posting_interview", "INFO") as logs:
            context = await self.prepare()
        snap = self.stored_snapshot()
        self.assertEqual(snap["profile_text"], "공고별 서류")
        self.assertEqual(snap["posting"]["source"], "POSTING_ANALYSIS")
        self.assertEqual(snap["posting"]["requested_posting_public_id"], POSTING_ID)
        self.assertEqual((snap["posting"]["submission_version"], snap["posting"]["analyzer_version"]), (1, "test#1"))
        self.assertEqual((snap["posting"]["job"], snap["posting"]["role"]), ("DEVELOPER", "BACKEND"))
        self.assertEqual(snap["selection"]["strategy"], "posting_relevance")
        self.assertEqual(snap["selection"]["posting_public_id"], POSTING_ID)
        self.assertEqual([s["starter_id"] for s in snap["starters"]], [FIRST_PROJECT_STARTER_ID])
        self.assertEqual(snap["starters"][0]["project_title"], "Aurora")
        self.assertEqual([t["requirement_id"] for t in snap["posting"]["topics"]], ["R1", "R3"])
        self.assertEqual([t["mode"] for t in snap["posting"]["topics"]], ["DEEPEN", "PROBE"])
        self.planner.assert_not_called()
        self.assertEqual(context.posting, snap["posting"])
        self.assertEqual(context.portfolio_question_number, 3)
        line = "\n".join(logs.output)
        self.assertIn(SESSION_ID, line)
        self.assertIn("POSTING_ANALYSIS", line)
        self.assertIn("R1", line)
        self.assertNotIn("공고별 서류", line)

    async def test_jd_only_uses_applicant_documents_and_jd_topics(self):
        self.save_jd()
        await self.prepare()
        snap = self.stored_snapshot()
        self.assertEqual(snap["profile_text"], "지원자 서류")
        self.assertEqual(snap["posting"]["source"], "JD_ANALYSIS")
        self.assertEqual((snap["posting"]["job"], snap["posting"]["role"]), ("DEVELOPER", "BACKEND"))
        self.assertIsNone(snap["posting"]["submission_version"])
        self.assertEqual(ids(snap["posting"]["topics"]), [(1, "R1", None), (2, "R2", None), (3, "P1", None)])
        self.planner.return_value.forward.assert_called_once()
        self.assertEqual(self.planner.return_value.forward.call_args.kwargs, {"role": "BACKEND", "job": "DEVELOPER"})

    async def test_no_analysis_pins_applicant_source(self):
        await self.prepare()
        snap = self.stored_snapshot()
        self.assertEqual(snap["profile_text"], "지원자 서류")
        self.assertEqual(snap["posting"], {"requested_posting_public_id": POSTING_ID, "source": "APPLICANT",
                                           "submission_version": None, "analyzer_version": None,
                                           "job": None, "role": None, "topics": []})
        self.assertEqual(self.planner.return_value.forward.call_args.kwargs, {"role": "요청 직무", "job": "요청 직군"})

    async def test_null_posting_pins_applicant_without_request_id(self):
        self.save_posting()
        await self.prepare(None)
        snap = self.stored_snapshot()
        self.assertEqual(snap["profile_text"], "지원자 서류")
        self.assertEqual((snap["posting"]["source"], snap["posting"]["requested_posting_public_id"]),
                         ("APPLICANT", None))
        self.assertEqual(snap["posting"]["topics"], [])

    async def test_api_path_keeps_no_posting_key(self):
        self.save_posting()
        context = await self.prepare(request=False)
        snap = self.stored_snapshot()
        self.assertNotIn("posting", snap)
        self.assertEqual(snap["profile_text"], "지원자 서류")
        self.assertIsNone(context.posting)
        self.planner.return_value.forward.assert_called_once()
        # A later posting request on that session keeps the applicant-level snapshot and says so.
        with self.assertLogs("services.posting_interview", "INFO") as logs:
            again = await self.prepare()
        self.assertEqual(self.stored_snapshot(), snap)
        self.assertEqual(again, context)
        self.assertIn("no posting input", logs.output[0])

    async def test_pinned_input_does_not_follow_a_newer_analysis(self):
        self.save_posting()
        first = await self.prepare()
        pinned = self.stored_snapshot()
        self.save_posting(version=2, profile_text="새 공고별 서류", projects=[posting_project(3, "Cosmos")],
                          focus=[req("R2", "REQUIRED", "MET")])
        again = await self.prepare()
        self.assertEqual(self.stored_snapshot(), pinned)
        self.assertEqual(again, first)
        self.assertEqual(again.profile_text, "공고별 서류")

    async def test_insufficient_posting_uses_documents_without_topics(self):
        self.save_posting(jd_status="INSUFFICIENT")
        await self.prepare()
        snap = self.stored_snapshot()
        self.assertEqual(snap["posting"]["source"], "POSTING_ANALYSIS")
        self.assertEqual(snap["profile_text"], "공고별 서류")
        self.assertEqual([s["starter_id"] for s in snap["starters"]], [FIRST_PROJECT_STARTER_ID])
        self.assertEqual(snap["posting"]["topics"], [])

    async def test_posting_without_valid_project_has_three_topic_slots(self):
        broken = posting_project(1, "Aurora", source_kind="profile")
        self.save_posting(projects=[broken])
        context = await self.prepare()
        snap = self.stored_snapshot()
        self.assertEqual(snap["starters"], [])
        self.assertEqual(snap["selection"]["strategy"], "posting_relevance")
        self.assertEqual(ids(snap["posting"]["topics"]), [(1, "R1", "DEEPEN"), (2, "R3", "PROBE"), (3, "R2", "DEEPEN")])
        self.assertIsNone(context.portfolio_question_number)
        self.planner.assert_not_called()

    async def test_other_applicants_posting_row_is_rejected(self):
        from services.portfolio import PortfolioSelectionError
        for table, save in (("posting_analyses", lambda: self.save_posting(applicant_id=7)),
                            ("posting_jd_analyses", lambda: self.save_jd(applicant_id=7))):
            with self.subTest(table=table):
                self.db.query(self.models.PostingAnalysis).delete()
                self.db.query(self.models.PostingJdAnalysis).delete()
                self.db.commit()
                save()
                with self.assertRaisesRegex(PortfolioSelectionError, "Interview posting owner mismatch."):
                    await self.prepare()
                self.db.rollback()
                with self.factory() as other:
                    self.assertEqual(other.query(self.models.InterviewSession).count(), 0)

    def test_starter_mapping_matches_the_snapshot_shape(self):
        from services.posting_interview import posting_starters
        project = posting_project(1, "Aurora")
        project["starter"]["selection_reason"]["attribution_warning_pages"] = [1]
        starter, = posting_starters([posting_project(2, "Borealis", kind="unassigned"), project])
        self.assertEqual(starter, {
            "starter_id": "starter-1", "group_id": "project-1", "project_id": "project-1", "project_title": "Aurora",
            "question": project["starter"]["question"], "purpose": "depth", "project_text": project["content"],
            "source_pages": [1], "evidence": project["starter"]["evidence"],
            "selection_reason": project["starter"]["selection_reason"], "warning_pages": [1],
            "source_kind": "pdf", "kind": "project"})
        self.assertEqual(posting_starters([]), [])


OTHER_POSTING_ID = "9b2f6d1e-3c4a-4e8b-9f10-2a3b4c5d6e7f"


class HandlerRegression(PinningFixture):
    """The dispatcher pins the posting input on the first question and rejects a different posting later."""

    def setUp(self):
        super().setUp()
        from unittest.mock import AsyncMock, MagicMock
        profile = self.db.query(self.models.ApplicantProfile).one()
        profile.essays = [{"question": "지원 동기", "answer": "지원자 서류"}]
        self.db.commit()
        self.manager = self.dispatcher.InterviewQuestionManager
        self.manager.return_value.generate_next_question = AsyncMock(return_value=("S_01_00", "질문"))
        self.manager.return_value.assessment_plans = {}
        self.manager.return_value.evidence_observations = None
        self.channel = MagicMock()

    async def ask(self, event_id="iq-1", **data):
        await self.dispatcher.handle_interview_question(parse(question_body(event_id=event_id, **data)),
                                                        self.db, self.channel)

    async def report(self, **data):
        await self.dispatcher.handle_interview_report(parse(report_body(**data)), self.db, self.channel)

    def second(self, posting_public_id):
        data = {"sequence": 2, "last_question_code": "S_01_00",
                "last_interview": {"question": "질문", "answer": "답변"}}
        if posting_public_id is not None:
            data["posting_public_id"] = posting_public_id
        return data

    def published(self):
        return [call.args[1].data.question for call in self.dispatcher.publish_event.await_args_list]

    def saved_count(self):
        with self.factory() as other:
            return other.query(self.models.InterviewQuestion).count()

    async def test_first_question_uses_the_pinned_posting(self):
        self.save_posting()
        await self.ask(posting_public_id=POSTING_ID, role="FRONTEND", job="요청 직군")
        kwargs = self.manager.call_args.kwargs
        self.assertEqual(kwargs["essays"], "공고별 서류")
        self.assertEqual((kwargs["role"], kwargs["job"]), ("BACKEND", "DEVELOPER"))
        self.assertEqual([t["requirement_id"] for t in kwargs["posting_topics"]], ["R1", "R3"])
        self.assertEqual([s["starter_id"] for s in kwargs["starter_questions"]], [FIRST_PROJECT_STARTER_ID])
        self.assertEqual(self.stored_snapshot()["posting"]["requested_posting_public_id"], POSTING_ID)
        self.assertEqual(self.published(), ["질문"])

    async def test_null_posting_role_falls_back_to_request(self):
        self.save_posting(role=None)
        await self.ask(posting_public_id=POSTING_ID, role="FRONTEND")
        kwargs = self.manager.call_args.kwargs
        self.assertEqual((kwargs["role"], kwargs["job"]), ("FRONTEND", "DEVELOPER"))
        self.assertEqual(kwargs["essays"], "공고별 서류")

    async def test_second_question_with_another_posting_is_rejected(self):
        from services.portfolio import PortfolioSelectionError
        self.save_posting()
        await self.ask(posting_public_id=POSTING_ID)
        for posting_public_id in (OTHER_POSTING_ID, None):
            with self.subTest(posting_public_id=posting_public_id):
                with self.assertLogs("services.posting_interview", "WARNING") as logs, \
                        self.assertRaisesRegex(PortfolioSelectionError, "Interview posting mismatch."):
                    await self.ask(event_id="iq-2", **self.second(posting_public_id))
                self.assertIn(SESSION_ID, logs.output[0])
                self.assertNotIn("공고별 서류", logs.output[0])
                self.db.rollback()
                self.assertEqual(self.manager.call_count, 1)
                self.assertEqual(self.published(), ["질문"])
                self.assertEqual(self.saved_count(), 1)

    async def test_report_with_another_posting_is_rejected(self):
        from unittest.mock import patch
        from services.portfolio import PortfolioSelectionError
        self.save_posting()
        await self.prepare()
        self.db.add(self.models.InterviewTranscript(interview_session_id=SESSION_ID, applicant_id=42,
                                                    skill_interview={"turns": []}, culture_interview={"turns": []}))
        self.db.commit()
        for posting_public_id in (OTHER_POSTING_ID, None):
            with self.subTest(posting_public_id=posting_public_id):
                data = {} if posting_public_id is None else {"posting_public_id": posting_public_id}
                with self.assertLogs("services.posting_interview", "WARNING"), \
                        self.assertRaisesRegex(PortfolioSelectionError, "Interview posting mismatch."):
                    await self.report(**data)
        # The pinned posting passes the check and reaches the evaluation input.
        reached = RuntimeError("evaluation input reached")
        with patch.object(self.dispatcher, "evaluation_context", side_effect=reached):
            with self.assertRaises(RuntimeError) as raised:
                await self.report(posting_public_id=POSTING_ID)
        self.assertIs(raised.exception, reached)
        self.dispatcher.publish_event.assert_not_awaited()

    async def test_session_pinned_with_null_posting_accepts_a_later_id(self):
        from unittest.mock import patch
        self.save_posting()
        await self.ask()
        snap = self.stored_snapshot()
        self.assertEqual((snap["posting"]["source"], snap["posting"]["requested_posting_public_id"]),
                         ("APPLICANT", None))
        await self.ask(event_id="iq-2", **self.second(POSTING_ID))
        self.assertEqual(self.manager.call_count, 2)
        self.assertEqual(self.published(), ["질문", "질문"])
        self.assertEqual(self.stored_snapshot(), snap)
        self.db.add(self.models.InterviewTranscript(interview_session_id=SESSION_ID, applicant_id=42,
                                                    skill_interview={"turns": []}, culture_interview={"turns": []}))
        self.db.commit()
        reached = RuntimeError("evaluation input reached")
        with patch.object(self.dispatcher, "evaluation_context", side_effect=reached):
            with self.assertRaises(RuntimeError) as raised:
                await self.report(posting_public_id=POSTING_ID)
        self.assertIs(raised.exception, reached)
        self.assertEqual(self.stored_snapshot(), snap)

    async def test_session_without_posting_snapshot_accepts_any_posting(self):
        self.save_posting()
        await self.prepare(request=False)
        snap = self.stored_snapshot()
        with self.assertLogs("services.posting_interview", "INFO"):
            await self.ask(posting_public_id=POSTING_ID, role="FRONTEND")
        kwargs = self.manager.call_args.kwargs
        self.assertEqual((kwargs["essays"], kwargs["role"], kwargs["job"]), ("지원자 서류", "FRONTEND", "DEVELOPER"))
        self.assertIsNone(kwargs["posting_topics"])
        self.assertEqual(self.stored_snapshot(), snap)
        self.assertEqual(self.published(), ["질문"])

    async def test_redelivered_question_with_posting_replays(self):
        self.save_posting()
        await self.ask(posting_public_id=POSTING_ID)
        await self.ask(posting_public_id=POSTING_ID)
        self.assertEqual(self.manager.call_count, 1)
        self.assertEqual(self.published(), ["질문", "질문"])
        self.assertEqual(self.saved_count(), 1)

    async def test_question_without_posting_keeps_request_role(self):
        self.save_posting()
        await self.ask(role="FRONTEND", job="요청 직군")
        kwargs = self.manager.call_args.kwargs
        self.assertEqual((kwargs["role"], kwargs["job"]), ("FRONTEND", "요청 직군"))
        self.assertEqual(kwargs["essays"], "Q: 지원 동기\nA: 지원자 서류")
        self.assertEqual(kwargs["posting_topics"], [])
        self.assertEqual(self.stored_snapshot()["posting"]["source"], "APPLICANT")


# Child-process classes replace models.database or need it replaced.
PARENT_CLASSES = (IsolatedRegression,)
CHILD_CLASSES = (ContractRegression, TopicRules, PinningRegression, HandlerRegression)


def load_tests(loader, tests, pattern):
    child = os.getenv(CHILD_ENV) == "1"
    if child and PostingAnalysisFixture._initialized is None:
        # Replace models.database before ContractRegression imports the real one.
        from test_applicant_analysis import initialize_models
        PostingAnalysisFixture._initialized = initialize_models()
    classes = CHILD_CLASSES if child else PARENT_CLASSES
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in classes)


if __name__ == "__main__":
    unittest.main()
