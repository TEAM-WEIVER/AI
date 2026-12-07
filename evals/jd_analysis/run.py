"""Score JD analysis predictions against the labeled cases.

    python -m evals.jd_analysis.run --baseline [--private] [--html PATH]
    python -m evals.jd_analysis.run --luna [--private] [--html PATH] [--save-predictions PATH]
    python -m evals.jd_analysis.run --predictions preds.json [--private] [--html PATH] [--json]

`preds.json` maps case id -> `POSTING_JD_ANALYSIS_COMPLETED.data` (requirements may add `quote`).
`--baseline` uses the rule-based analyzer; `--luna` calls `modules.jd_analysis` (needs OPENAI_API_KEY,
e.g. inside the local Docker container). Cases without a prediction score as empty output.
Reports embed JD text; keep reports built with `--private` under the ignored `reports/` folder.
"""
import argparse
import json
import sys
from pathlib import Path

from evals.jd_analysis import baseline
from evals.jd_analysis.report import render
from evals.jd_analysis.scoring import aggregate, load_cases, score_case, validate_case

BASELINE_NOTE = ("규칙 기반 기준선은 LLM이 아니며, 합성 케이스를 본 뒤 작성해 합성 케이스 점수가 낙관적입니다. "
    "섹션 제목 없는 문단형 공고에서 약한 것이 실제 한계입니다. 판단은 실제 공고(private) 결과로 하세요.")


def _fmt(value):
    return "-" if value is None else f"{value:.2f}"


def _print_summary(summary, missing):
    print(f"cases: {summary['cases']}  (missing predictions: {missing})")
    for key in ("jd_status", "insufficient_clean", "job", "role", "experience_type",
            "experience_years", "culture_in_jd"):
        s = summary[key]
        print(f"{key:<22} {s['correct']}/{s['total']}  {_fmt(s['rate'])}")
    for key in ("requirements_required", "requirements_preferred", "tech_stack", "tech_required"):
        s = summary[key]
        print(f"{key:<22} P {_fmt(s['precision'])}  R {_fmt(s['recall'])}  F1 {_fmt(s['f1'])}")
    print(f"{'requirement_kind_acc':<22} {_fmt(summary['requirement_kind_accuracy'])}")
    print(f"{'responsibility_leak':<22} {_fmt(summary['responsibility_leak_rate'])}")
    print(f"{'tech_level_acc':<22} {_fmt(summary['tech_level_accuracy'])}")


def _predict_with_llm(cases):
    """One provider call per case. Progress logs carry case ids only, never posting text."""
    import time
    from modules.jd_analysis import JdAnalysisError, JdAnalyzer
    analyzer, predictions, failed = JdAnalyzer(), {}, []
    for n, case in enumerate(cases, 1):
        started = time.monotonic()
        try:
            predictions[case["id"]] = analyzer.analyze(**case["input"])
            status = "ok"
        except JdAnalysisError:
            failed.append(case["id"])
            status = "failed"
        print(f"[{n}/{len(cases)}] {case['id']} {status} {time.monotonic() - started:.1f}s", file=sys.stderr)
    return predictions, failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--predictions", help="JSON file of case id -> prediction")
    source.add_argument("--baseline", action="store_true", help="use the rule-based analyzer")
    source.add_argument("--luna", action="store_true", help="call the LLM analyzer (modules.jd_analysis)")
    parser.add_argument("--save-predictions", help="write predictions JSON (for re-scoring without new calls)")
    parser.add_argument("--private", action="store_true", help="also score cases in private/")
    parser.add_argument("--html", help="write an HTML report to this path")
    parser.add_argument("--json", action="store_true", help="print the aggregate as JSON")
    parser.add_argument("--label", help="prediction source name shown in the report")
    args = parser.parse_args(argv)

    cases = load_cases(include_private=args.private)
    invalid = {c.get("id", "?"): validate_case(c) for c in cases if validate_case(c)}
    if invalid:
        print(json.dumps(invalid, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    if args.baseline:
        predictions, label, note = baseline.predict(cases), "규칙 기반 기준선(baseline)", BASELINE_NOTE
    elif args.luna:
        predictions, failed = _predict_with_llm(cases)
        from modules.llm import LUNA_MODEL_NAME
        label = f"LLM 분석기 ({LUNA_MODEL_NAME})"
        note = f"호출 실패 {len(failed)}건: {', '.join(failed)}" if failed else None
    else:
        with open(args.predictions, encoding="utf-8") as f:
            predictions = json.load(f)
        label, note = args.label or Path(args.predictions).name, None

    if args.save_predictions:
        out = Path(args.save_predictions)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(predictions, ensure_ascii=False, indent=2), encoding="utf-8")
    results = {c["id"]: score_case(c["gold"], predictions.get(c["id"])) for c in cases}
    summary = aggregate(results)
    if args.html:
        out = Path(args.html)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(cases, predictions, results, prediction_label=label, note=note), encoding="utf-8")
        print(f"report: {out}", file=sys.stderr)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_summary(summary, sum(c["id"] not in predictions for c in cases))
    return 0


if __name__ == "__main__":
    sys.exit(main())
