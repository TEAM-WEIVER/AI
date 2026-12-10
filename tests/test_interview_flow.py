import sys
import types
import unittest
from pathlib import Path


def _install_dependency_stubs():
    dspy = types.ModuleType("dspy")
    dspy.Signature = object
    dspy.InputField = lambda *args, **kwargs: None
    dspy.OutputField = lambda *args, **kwargs: None
    dspy.ChainOfThought = lambda *args, **kwargs: None
    sys.modules.setdefault("dspy", dspy)

    sqlalchemy = types.ModuleType("sqlalchemy")
    sqlalchemy_orm = types.ModuleType("sqlalchemy.orm")
    sqlalchemy_orm.Session = object
    sys.modules.setdefault("sqlalchemy", sqlalchemy)
    sys.modules.setdefault("sqlalchemy.orm", sqlalchemy_orm)

    models = types.ModuleType("models")
    # Real submodules (e.g. models.skill_graph) stay importable for test modules loaded later.
    models.__path__ = [str(Path(__file__).resolve().parents[1] / "models")]

    models_schemas = types.ModuleType("models.schemas")

    class InterviewResponse:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class InterviewHistoryEntry:
        pass

    models_schemas.InterviewResponse = InterviewResponse
    models_schemas.InterviewHistoryEntry = InterviewHistoryEntry

    models_database = types.ModuleType("models.database")
    models_database.InterviewSession = object

    sys.modules.setdefault("models", models)
    sys.modules.setdefault("models.schemas", models_schemas)
    sys.modules.setdefault("models.database", models_database)


_install_dependency_stubs()

from modules import interview


class InterviewFlowTest(unittest.TestCase):
    def test_regular_question_flow(self):
        code = interview.next_regular_question_code(None)
        codes = []

        for _ in range(20):
            codes.append(code)
            if code == interview.END_QUESTION_CODE:
                break
            code = interview.next_regular_question_code(code)

        self.assertEqual(
            codes,
            [
                "S_01_00",
                "S_01_01",
                "S_01_02",
                "S_02_00",
                "S_02_01",
                "S_02_02",
                "S_03_00",
                "S_03_01",
                "S_03_02",
                "C_01_00",
                "C_02_00",
                "C_03_00",
                "E_00_00",
            ],
        )

    def test_posting_topic_fixes_the_block_topic_and_probe_intent(self):
        starter = {"project_title": "주문 시스템", "question": "q", "purpose": "p", "warning_pages": [], "project_text": "t"}
        topics = [{"question_number": 1, "requirement_id": "R1", "kind": "REQUIRED", "text": "Java/Spring 서버 개발", "skills": [], "mode": "DEEPEN"},
                  {"question_number": 2, "requirement_id": "R3", "kind": "REQUIRED", "text": "AWS 기반 서비스 운영", "skills": [], "mode": "PROBE"}]
        iv = interview.Interview(db=None, session_id=0, job="", essays="", role="", name="", user_id=1,
                                 starter_questions=[starter], portfolio_question_number=3, posting_topics=topics)
        slot = lambda code: interview._slot_for_code(code, 3, 3)
        root2 = iv._assessment_plan(slot("S_02_00"))
        self.assertEqual(root2["topic"], "AWS 기반 서비스 운영")
        self.assertEqual(root2["posting_requirement"], {"requirement_id": "R3", "mode": "PROBE"})
        self.assertTrue(root2["question_intent"].startswith("서류에 근거가 없는 요건이다."))
        self.assertEqual(iv._assessment_plan(slot("S_01_00"))["topic"], "Java/Spring 서버 개발")
        self.assertNotIn("posting_requirement", iv._assessment_plan(slot("S_03_00")))
        iv.assessment_plans["S_02_00"] = root2
        self.assertEqual(iv._assessment_plan(slot("S_02_01"))["topic"], "AWS 기반 서비스 운영")

    def test_without_posting_topics_plans_are_unchanged(self):
        starter = {"project_title": "주문 시스템", "question": "q", "purpose": "p", "warning_pages": [], "project_text": "t"}
        iv = interview.Interview(db=None, session_id=0, job="", essays="", role="", name="", user_id=1,
                                 starter_questions=[starter], portfolio_question_number=3)
        plan = iv._assessment_plan(interview._slot_for_code("S_01_00", 3, 3))
        self.assertNotIn("posting_requirement", plan)
        self.assertEqual(plan["topic"], "")

    def test_posting_topics_ignored_on_starter_slots_in_legacy_shape(self):
        starters = [{"project_title": f"프로젝트{i}", "question": "q", "purpose": "p", "warning_pages": [], "project_text": "t"} for i in (1, 2, 3)]
        topics = [{"question_number": 1, "requirement_id": "R1", "kind": "REQUIRED", "text": "A", "skills": [], "mode": "PROBE"},
                  {"question_number": 2, "requirement_id": "R2", "kind": "REQUIRED", "text": "B", "skills": [], "mode": "DEEPEN"}]
        iv = interview.Interview(db=None, session_id=0, job="", essays="", role="", name="", user_id=1,
                                 technical_question_count=3, starter_questions=starters,
                                 portfolio_question_number=None, posting_topics=topics)
        for n in (1, 2):
            plan = iv._assessment_plan(interview._slot_for_code(f"S_0{n}_00", 3, None))
            self.assertEqual(plan["topic"], f"프로젝트{n}")
            self.assertNotIn("posting_requirement", plan)
            self.assertFalse(plan["question_intent"].startswith("서류에 근거가 없는"))

    def test_probe_prefixes_result_intent_and_deepen_does_not(self):
        topics = [{"question_number": 1, "requirement_id": "R1", "kind": "REQUIRED", "text": "A", "skills": [], "mode": "PROBE"},
                  {"question_number": 2, "requirement_id": "R2", "kind": "REQUIRED", "text": "B", "skills": [], "mode": "DEEPEN"}]
        starter = {"project_title": "p", "question": "q", "purpose": "p", "warning_pages": [], "project_text": "t"}
        iv = interview.Interview(db=None, session_id=0, job="", essays="", role="", name="", user_id=1,
                                 starter_questions=[starter], portfolio_question_number=3, posting_topics=topics)
        result = types.SimpleNamespace(question_intent="의도", focus_topic="")
        slot = lambda code: interview._slot_for_code(code, 3, 3)
        self.assertEqual(iv._assessment_plan(slot("S_01_00"), result)["question_intent"],
                         "서류에 근거가 없는 요건이다. 경험을 단정하지 말고 원리나 비슷한 경험에서 시작한다. 의도")
        self.assertEqual(iv._assessment_plan(slot("S_02_00"), result)["question_intent"], "의도")

    def test_culture_retry_moves_to_next_regular_question(self):
        self.assertTrue(interview._can_retry_culture_answer("C_01_00"))
        self.assertFalse(interview._can_retry_culture_answer("C_01_R1"))
        self.assertEqual(interview.next_regular_question_code("C_01_R1"), "C_02_00")

    def test_legacy_state_mapping_is_backward_compatible(self):
        self.assertEqual(interview.question_code_for_state(0), "S_01_00")
        self.assertEqual(interview.question_code_for_state(101), "S_01_01")
        self.assertEqual(interview.legacy_state_for_code("S_01_01"), 101)

    def test_previous_helper_composition_still_returns_question_code(self):
        next_state = interview.state_for_next_question("S_01_00")
        self.assertEqual(interview.question_code_for_state(next_state), "S_01_01")


if __name__ == "__main__":
    unittest.main()
