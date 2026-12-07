import copy
import unittest

from evals.jd_analysis.scoring import (
    aggregate, load_cases, normalize_skill, score_case, similarity, validate_case,
)


def _as_prediction(gold):
    """Render a gold label as a perfect contract-shaped prediction."""
    if gold["jd_status"] != "OK":
        return {"jd_status": gold["jd_status"], "requirements": [], "tech_stack": [], "culture_signals": []}
    return {
        "jd_status": "OK", "job": gold["job"], "role": gold["role"],
        "experience_level": dict(gold["experience_level"]),
        "requirements": [dict(r) for r in gold["requirements"]],
        "tech_stack": [{"skill": s, "level": level} for level, skills in gold["tech_stack"].items() for s in skills],
        "culture_signals": [{"text": "x", "source": "JD", "source_url": None}] if gold["culture_in_jd"] else [],
    }


class JdEvalCasesTest(unittest.TestCase):
    def test_committed_cases_are_valid(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 16)
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertEqual(validate_case(case), [])

    def test_gold_as_prediction_scores_perfectly(self):
        cases = load_cases()
        results = {c["id"]: score_case(c["gold"], _as_prediction(c["gold"])) for c in cases}
        summary = aggregate(results)
        for key in ("jd_status", "insufficient_clean", "job", "role", "experience_type",
                "experience_years", "culture_in_jd"):
            self.assertEqual(summary[key]["rate"], 1.0, key)
        for key in ("requirements_required", "requirements_preferred", "tech_stack", "tech_required"):
            self.assertEqual(summary[key]["f1"], 1.0, key)
        self.assertEqual(summary["responsibility_leak_rate"], 0.0)


class JdEvalScoringTest(unittest.TestCase):
    def setUp(self):
        self.cases = {c["id"]: c for c in load_cases()}

    def test_responsibility_lifted_into_requirements_counts_as_leak(self):
        gold = self.cases["syn-05-responsibilities-trap"]["gold"]
        pred = _as_prediction(gold)
        pred["requirements"].append({"kind": "REQUIRED", "text": "Kubernetes 기반 배포 파이프라인 구축 및 운영 경험"})
        result = score_case(gold, pred)
        self.assertEqual(result["responsibility_leaks"], 1)
        self.assertEqual(result["requirements"]["REQUIRED"]["fp"], 1)

    def test_wrong_kind_is_a_miss_and_a_false_positive(self):
        gold = self.cases["syn-04-inline-preferred"]["gold"]
        pred = _as_prediction(gold)
        for r in pred["requirements"]:
            if "Kubernetes" in r["text"]:
                r["kind"] = "REQUIRED"
        result = score_case(gold, pred)
        self.assertEqual(result["kind_correct"], result["kind_total"] - 1)
        self.assertEqual(result["requirements"]["PREFERRED"]["fn"], 1)
        self.assertEqual(result["requirements"]["REQUIRED"]["fp"], 1)

    def test_quote_is_preferred_over_paraphrased_text(self):
        gold = self.cases["syn-15-english-mixed"]["gold"]
        pred = _as_prediction(gold)
        for r in pred["requirements"]:
            r["quote"], r["text"] = r["text"], "완전히 다른 한국어 요약"
        result = score_case(gold, pred)
        self.assertEqual(result["kind_correct"], len(gold["requirements"]))

    def test_ignorable_line_is_neither_hit_nor_penalty(self):
        gold = self.cases["syn-08-ai-llm"]["gold"]
        pred = _as_prediction(gold)
        pred["requirements"].append({"kind": "REQUIRED", "text": "학력 무관, 경력 1년 이상 지원 가능"})
        result = score_case(gold, pred)
        self.assertEqual(result["requirements"]["REQUIRED"]["fp"], 0)
        self.assertEqual(result["requirements"]["REQUIRED"]["fn"], 0)

    def test_insufficient_case_penalizes_invented_requirements(self):
        gold = self.cases["syn-10-image-only"]["gold"]
        clean = score_case(gold, {"jd_status": "INSUFFICIENT", "requirements": [], "tech_stack": []})
        invented = score_case(gold, {"jd_status": "OK", "requirements": [{"kind": "REQUIRED", "text": "경력 3년 이상"}]})
        self.assertTrue(clean["jd_status_correct"] and clean["insufficient_clean"])
        self.assertFalse(invented["jd_status_correct"] or invented["insufficient_clean"])

    def test_missing_prediction_scores_as_empty(self):
        gold = self.cases["syn-01-backend-java-structured"]["gold"]
        result = score_case(gold, None)
        self.assertFalse(result["jd_status_correct"])
        self.assertEqual(result["requirements"]["REQUIRED"]["fn"], 3)
        self.assertEqual(result["tech"]["fn"], 7)
        self.assertFalse(result["experience_years_correct"] or result["culture_correct"])

    def test_skill_aliases_and_levels(self):
        self.assertEqual(normalize_skill("React.js"), normalize_skill("react"))
        self.assertEqual(normalize_skill("k8s"), normalize_skill("Kubernetes"))
        self.assertEqual(normalize_skill("Spring Boot"), normalize_skill("springboot"))
        gold = self.cases["syn-01-backend-java-structured"]["gold"]
        pred = _as_prediction(gold)
        for item in pred["tech_stack"]:
            if item["skill"] == "Kafka":
                item["level"] = "REQUIRED"
        result = score_case(gold, pred)
        self.assertEqual(result["tech_level_correct"], result["tech_level_total"] - 1)
        self.assertEqual(result["tech_required"]["fp"], 1)

    def test_similarity_ignores_english_filler_words(self):
        self.assertLess(similarity("Strong experience with Go and gRPC",
            "Experience with AWS and Kubernetes in production"), 0.5)

    def test_validate_flags_ungrounded_requirement(self):
        case = copy.deepcopy(self.cases["syn-01-backend-java-structured"])
        case["gold"]["requirements"].append({"kind": "REQUIRED", "text": "Rust 시스템 프로그래밍 경험", "skills": []})
        self.assertTrue(any("not grounded" in p for p in validate_case(case)))


class JdEvalBaselineAndReportTest(unittest.TestCase):
    def test_baseline_output_follows_contract_shape(self):
        from evals.jd_analysis.baseline import predict
        cases = load_cases()
        preds = predict(cases)
        self.assertEqual(set(preds), {c["id"] for c in cases})
        for pred in preds.values():
            self.assertIn(pred["jd_status"], ("OK", "INSUFFICIENT"))
            for r in pred["requirements"]:
                self.assertIn(r["kind"], ("REQUIRED", "PREFERRED"))
                self.assertTrue(r["quote"])
            for t in pred["tech_stack"]:
                self.assertIn(t["level"], ("REQUIRED", "PREFERRED", "MENTIONED"))

    def test_report_escapes_pasted_text(self):
        from evals.jd_analysis.report import render
        case = copy.deepcopy(load_cases()[0])
        case["input"]["description"] += "\n<script>alert(1)</script>"
        pred = _as_prediction(case["gold"])
        pred["requirements"].append({"kind": "REQUIRED", "text": "<img src=x onerror=alert(1)>"})
        results = {case["id"]: score_case(case["gold"], pred)}
        html = render([case], {case["id"]: pred}, results, prediction_label="<b>x</b>")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_run_writes_html_report(self):
        import io
        import tempfile
        from contextlib import redirect_stderr, redirect_stdout
        from pathlib import Path
        from evals.jd_analysis.run import main
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.html"
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--baseline", "--html", str(out)]), 0)
            self.assertIn("JD 분석 평가 리포트", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
