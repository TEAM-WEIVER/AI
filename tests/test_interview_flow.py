import sys
import types
import unittest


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
    models.__path__ = []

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

    def test_culture_retry_moves_to_next_regular_question(self):
        self.assertTrue(interview._can_retry_culture_answer("C_01_00"))
        self.assertFalse(interview._can_retry_culture_answer("C_01_R1"))
        self.assertEqual(interview.next_regular_question_code("C_01_R1"), "C_02_00")

    def test_next_question_phase(self):
        self.assertEqual(interview.phase_for_next_question(None), "technical")
        self.assertEqual(interview.phase_for_next_question("S_01_00"), "technical")
        self.assertEqual(interview.phase_for_next_question("S_03_02"), "culture")
        self.assertEqual(interview.phase_for_next_question("C_01_00"), "culture")
        self.assertEqual(interview.phase_for_next_question("C_01_R1"), "culture")
        self.assertEqual(interview.phase_for_next_question("C_03_00"), "culture")
        self.assertIsNone(interview.phase_for_next_question("C_03_R1"))

    def test_legacy_state_mapping_is_backward_compatible(self):
        self.assertEqual(interview.question_code_for_state(0), "S_01_00")
        self.assertEqual(interview.question_code_for_state(101), "S_01_01")
        self.assertEqual(interview.legacy_state_for_code("S_01_01"), 101)

    def test_previous_helper_composition_still_returns_question_code(self):
        next_state = interview.state_for_next_question("S_01_00")
        self.assertEqual(interview.question_code_for_state(next_state), "S_01_01")


if __name__ == "__main__":
    unittest.main()
