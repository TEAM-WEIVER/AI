"""Deterministic scoring of JD analysis output against labeled cases (WEI-16 contract ①).

A prediction has the shape of `POSTING_JD_ANALYSIS_COMPLETED.data`. Each predicted requirement may
also carry `quote`, the verbatim JD span it came from (the AI stores it for grounding). Matching
uses `quote` when present, else `text`, against near-verbatim gold texts by token similarity.
Paraphrased or translated `text` without `quote` matches unreliably.
"""
import json
import re
from pathlib import Path

from modules.normalize import canonical_skill, skill_key

CASES_DIR = Path(__file__).parent / "cases"
PRIVATE_DIR = Path(__file__).parent / "private"

KINDS = ("REQUIRED", "PREFERRED")
LEVELS = ("REQUIRED", "PREFERRED", "MENTIONED")
JD_STATUSES = ("OK", "INSUFFICIENT")
JOBS = ("DEVELOPER", "PLANNING", "DESIGN", "DATA", "OTHER")
DEVELOPER_ROLES = ("BACKEND", "FRONTEND", "FULLSTACK", "MOBILE", "AI_ML", "DATA_ENGINEERING",
    "DEVOPS_INFRA", "EMBEDDED", "GAME", "QA", "SECURITY", "OTHER_DEV")
EXPERIENCE_TYPES = ("ENTRY", "EXPERIENCED", "ANY", "UNKNOWN")

# Two texts at or above this similarity are the same requirement.
MATCH_THRESHOLD = 0.5

def normalize_skill(name):
    """Skill comparison key: the production skill graph's canonical name, else the name itself."""
    return skill_key(canonical_skill(name) or "")


_LATIN_WORD = re.compile(r"[a-z][a-z0-9+#]*(?:\.[a-z0-9]+)*")
_LATIN_STOPWORDS = {"a", "an", "the", "and", "or", "with", "in", "of", "to", "for", "on", "at",
    "is", "are", "experience", "experienced", "years", "year", "strong"}


def _compact(text):
    return re.sub(r"[\s\W_]+", "", str(text).lower())


def _tokens(text):
    """Latin words as whole tokens (minus stopwords), other characters as bigrams."""
    lower = str(text).lower()
    words = {w for w in _LATIN_WORD.findall(lower) if w not in _LATIN_STOPWORDS}
    rest = _compact(_LATIN_WORD.sub(" ", lower))
    grams = {rest[i:i + 2] for i in range(len(rest) - 1)} or ({rest} if rest else set())
    return words | grams


def similarity(a, b):
    """Dice coefficient over `_tokens`, ignoring spaces and punctuation."""
    x, y = _tokens(a), _tokens(b)
    if not x or not y:
        return 0.0
    return 2 * len(x & y) / (len(x) + len(y))


def _greedy_match(preds, golds):
    """Pair predicted and gold texts by descending similarity; each item is used once."""
    pairs = sorted(((similarity(p, g), i, j) for i, p in enumerate(preds) for j, g in enumerate(golds)),
        reverse=True)
    used_p, used_g, matched = set(), set(), []
    for score, i, j in pairs:
        if score < MATCH_THRESHOLD:
            break
        if i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        matched.append((i, j))
    return matched


def _best(text, candidates):
    return max((similarity(text, c) for c in candidates), default=0.0)


def score_case(gold, pred):
    """Return raw counts and flags for one case. Aggregate them with `aggregate`."""
    # No usable output (missing case or no jd_status) must not earn credit by matching null/false gold.
    answered = bool(pred) and pred.get("jd_status") in JD_STATUSES
    pred = pred or {}
    result = {"jd_status_correct": pred.get("jd_status") == gold["jd_status"]}
    pred_reqs = [r for r in pred.get("requirements") or [] if r.get("quote") or r.get("text")]
    details = {"requirements": [], "tech": []}
    result["details"] = details
    if gold["jd_status"] != "OK":
        # An insufficient JD must not produce invented requirements.
        result["insufficient_clean"] = answered and not pred_reqs and not (pred.get("tech_stack") or [])
        details["requirements"] = [{"status": "invented", "kind": r.get("kind"), "pred": r.get("text"),
            "quote": r.get("quote"), "gold": None} for r in pred_reqs]
        return result

    result["job_correct"] = pred.get("job") == gold["job"]
    if gold["job"] == "DEVELOPER":
        result["role_correct"] = pred.get("role") == gold["role"]
    else:
        result["role_correct"] = similarity(pred.get("role") or "", gold["role"]) >= 0.5
    exp_gold, exp_pred = gold["experience_level"], pred.get("experience_level") or {}
    result["experience_type_correct"] = exp_pred.get("type") == exp_gold["type"]
    result["experience_years_correct"] = (answered and exp_pred.get("type") is not None
        and exp_pred.get("min_years") == exp_gold["min_years"])

    gold_reqs = gold["requirements"]
    pred_texts = [r.get("quote") or r["text"] for r in pred_reqs]
    matched = _greedy_match(pred_texts, [r["text"] for r in gold_reqs])
    matched_pred = {i for i, _ in matched}
    counts = {kind: {"tp": 0, "fp": 0, "fn": 0} for kind in KINDS}
    kind_correct = 0
    def pred_kind(r):
        return r.get("kind") if r.get("kind") in KINDS else "REQUIRED"

    def row(status, i=None, j=None):
        p = pred_reqs[i] if i is not None else {}
        g = gold_reqs[j] if j is not None else {}
        return {"status": status, "gold": g.get("text"), "gold_kind": g.get("kind"),
            "pred": p.get("text"), "quote": p.get("quote"), "kind": p.get("kind")}

    for i, j in matched:
        if pred_reqs[i].get("kind") == gold_reqs[j]["kind"]:
            kind_correct += 1
            counts[gold_reqs[j]["kind"]]["tp"] += 1
            details["requirements"].append(row("match", i, j))
        else:
            counts[gold_reqs[j]["kind"]]["fn"] += 1
            counts[pred_kind(pred_reqs[i])]["fp"] += 1
            details["requirements"].append(row("wrong_kind", i, j))
    matched_gold = {j for _, j in matched}
    for j, r in enumerate(gold_reqs):
        if j not in matched_gold:
            counts[r["kind"]]["fn"] += 1
            details["requirements"].append(row("missed", j=j))
    leaked, ignored = 0, 0
    for i, r in enumerate(pred_reqs):
        if i in matched_pred:
            continue
        if _best(pred_texts[i], gold.get("ignorable", [])) >= MATCH_THRESHOLD:
            ignored += 1
            details["requirements"].append(row("ignored", i))
            continue
        if _best(pred_texts[i], gold["responsibilities"]) >= MATCH_THRESHOLD:
            leaked += 1
            details["requirements"].append(row("leak", i))
        else:
            details["requirements"].append(row("extra", i))
        counts[pred_kind(r)]["fp"] += 1
    result["requirements"] = counts
    result["kind_correct"] = kind_correct
    result["kind_total"] = len(matched)
    result["responsibility_leaks"] = leaked
    result["predicted_requirements"] = len(pred_reqs) - ignored

    gold_levels = {normalize_skill(s): level for level in LEVELS for s in gold["tech_stack"][level]}
    pred_levels = {}
    for item in pred.get("tech_stack") or []:
        pred_levels.setdefault(normalize_skill(item.get("skill", "")), item.get("level"))
    common = set(gold_levels) & set(pred_levels)
    result["tech"] = {"tp": len(common), "fp": len(set(pred_levels) - set(gold_levels)),
        "fn": len(set(gold_levels) - set(pred_levels))}
    result["tech_level_correct"] = sum(gold_levels[s] == pred_levels[s] for s in common)
    for skill in sorted(set(gold_levels) | set(pred_levels)):
        g, pr = gold_levels.get(skill), pred_levels.get(skill)
        status = "missed" if pr is None else "extra" if g is None else "match" if g == pr else "wrong_level"
        details["tech"].append({"skill": skill, "gold": g, "pred": pr, "status": status})
    result["tech_level_total"] = len(common)
    required_pred = {s for s, level in pred_levels.items() if level == "REQUIRED"}
    required_gold = {s for s, level in gold_levels.items() if level == "REQUIRED"}
    result["tech_required"] = {"tp": len(required_pred & required_gold),
        "fp": len(required_pred - required_gold), "fn": len(required_gold - required_pred)}

    jd_culture = [c for c in pred.get("culture_signals") or [] if c.get("source") == "JD"]
    result["culture_correct"] = answered and bool(jd_culture) == gold["culture_in_jd"]
    return result


def _prf(c):
    precision = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
    recall = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
    f1 = (2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall else None)
    return {"precision": precision, "recall": recall, "f1": f1, **c}


def _rate(results, key):
    values = [r[key] for r in results if key in r]
    return {"correct": sum(values), "total": len(values),
        "rate": sum(values) / len(values) if values else None}


def aggregate(results):
    """Micro-averaged metrics over `score_case` results (a dict of case id -> result)."""
    rows = list(results.values())
    ok_rows = [r for r in rows if "requirements" in r]

    def total(path):
        out = {"tp": 0, "fp": 0, "fn": 0}
        for r in ok_rows:
            node = r
            for key in path:
                node = node[key]
            for k in out:
                out[k] += node[k]
        return out

    kind_total = sum(r["kind_total"] for r in ok_rows)
    level_total = sum(r["tech_level_total"] for r in ok_rows)
    predicted = sum(r["predicted_requirements"] for r in ok_rows)
    return {
        "cases": len(rows),
        "jd_status": _rate(rows, "jd_status_correct"),
        "insufficient_clean": _rate(rows, "insufficient_clean"),
        "job": _rate(ok_rows, "job_correct"),
        "role": _rate(ok_rows, "role_correct"),
        "experience_type": _rate(ok_rows, "experience_type_correct"),
        "experience_years": _rate(ok_rows, "experience_years_correct"),
        "requirements_required": _prf(total(("requirements", "REQUIRED"))),
        "requirements_preferred": _prf(total(("requirements", "PREFERRED"))),
        "requirement_kind_accuracy": (sum(r["kind_correct"] for r in ok_rows) / kind_total
            if kind_total else None),
        "responsibility_leak_rate": (sum(r["responsibility_leaks"] for r in ok_rows) / predicted
            if predicted else None),
        "tech_stack": _prf(total(("tech",))),
        "tech_required": _prf(total(("tech_required",))),
        "tech_level_accuracy": (sum(r["tech_level_correct"] for r in ok_rows) / level_total
            if level_total else None),
        "culture_in_jd": _rate(ok_rows, "culture_correct"),
    }


def validate_case(case):
    """Return a list of problems with a labeled case; empty when the case is usable."""
    problems = []
    for key in ("id", "input", "gold"):
        if key not in case:
            problems.append(f"missing {key}")
    if problems:
        return problems
    inp, gold = case["input"], case["gold"]
    for key in ("company_name", "position_name", "description"):
        if not isinstance(inp.get(key), str) or not inp[key].strip():
            problems.append(f"input.{key} must be a non-empty string")
    if gold.get("jd_status") not in JD_STATUSES:
        problems.append("gold.jd_status invalid")
        return problems
    if gold["jd_status"] != "OK":
        return problems
    if gold.get("job") not in JOBS:
        problems.append("gold.job invalid")
    if gold.get("job") == "DEVELOPER" and gold.get("role") not in DEVELOPER_ROLES:
        problems.append("gold.role must be a developer role code")
    exp = gold.get("experience_level") or {}
    if exp.get("type") not in EXPERIENCE_TYPES:
        problems.append("gold.experience_level.type invalid")
    lines = [line.strip(" -·•\t") for line in inp.get("description", "").splitlines() if line.strip()]
    for r in gold.get("requirements", []):
        if r.get("kind") not in KINDS:
            problems.append(f"requirement kind invalid: {r.get('text')}")
        grounded = (_compact(r.get("text", "")) in _compact(inp.get("description", ""))
            or _best(r.get("text", ""), lines) >= 0.6)
        if not grounded:
            problems.append(f"requirement not grounded in description: {r.get('text')}")
    if set(gold.get("tech_stack", {})) != set(LEVELS):
        problems.append("gold.tech_stack must have REQUIRED/PREFERRED/MENTIONED")
    else:
        seen = [normalize_skill(s) for level in LEVELS for s in gold["tech_stack"][level]]
        if len(seen) != len(set(seen)):
            problems.append("a skill appears under more than one level")
    if not isinstance(gold.get("culture_in_jd"), bool):
        problems.append("gold.culture_in_jd must be a boolean")
    return problems


def load_cases(include_private=False):
    dirs = [CASES_DIR] + ([PRIVATE_DIR] if include_private and PRIVATE_DIR.is_dir() else [])
    cases = []
    for directory in dirs:
        for path in sorted(directory.glob("*.json")):
            case = json.loads(path.read_text(encoding="utf-8"))
            if directory == PRIVATE_DIR:
                case.setdefault("source", "private")
            cases.append(case)
    return cases
