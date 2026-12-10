"""Interview focus ordering and portfolio project ranking for posting-scoped analysis (WEI-16 ②)."""

PROJECT_WEIGHTS = {"REQUIRED": 3, "PREFERRED": 2, "MENTIONED": 1}

_EVIDENCED = ("MET", "PARTIAL")


def _tier(item: dict) -> int:
    evidenced = item.get("status") in _EVIDENCED
    if item.get("kind") == "REQUIRED":
        return 0 if evidenced else 1
    return 2 if evidenced else 3


def interview_focus(coverage: list[dict], tech_stack: list[dict], document_skills: list[str]) -> list[dict]:
    from modules.normalize import skill_key

    ordered = sorted(enumerate(coverage), key=lambda pair: (_tier(pair[1]), pair[0]))
    focus = [
        {
            "requirement_id": item.get("requirement_id"),
            "kind": item.get("kind"),
            "text": item.get("text"),
            "status": item.get("status"),
            "mode": "DEEPEN" if item.get("status") in _EVIDENCED else "PROBE",
            "skills": list(item.get("skills") or []),
            "evidence_quotes": list(item.get("evidence_quotes") or []),
        }
        for _, item in ordered
    ]
    covered = {skill_key(s) for item in coverage for s in item.get("skills") or []}
    in_documents = {skill_key(s) for s in document_skills or []}
    seen = set()
    for tech in tech_stack or []:
        if tech.get("level") != "MENTIONED":
            continue
        skill = tech.get("skill")
        key = skill_key(skill)
        if not key or key in covered or key in seen or key not in in_documents:
            continue
        seen.add(key)
        focus.append({
            "requirement_id": None, "kind": "MENTIONED", "text": skill, "status": None,
            "mode": "DEEPEN", "skills": [skill], "evidence_quotes": [],
        })
    return focus


def rank_projects(projects: list[dict], coverage: list[dict], tech_stack: list[dict], units: list[dict]) -> list[dict]:
    pages_of = {u["id"]: u.get("page") for u in units if u.get("page") is not None}
    evidenced = []
    for item in coverage:
        if item.get("status") not in _EVIDENCED:
            continue
        pages = {pages_of[uid] for uid in item.get("evidence_unit_ids") or [] if uid in pages_of}
        if pages:
            evidenced.append((PROJECT_WEIGHTS.get(item.get("kind"), 0), pages))
    mentioned = [str(t["skill"]).casefold() for t in tech_stack or [] if t.get("level") == "MENTIONED" and t.get("skill")]

    scored = []
    for index, project in enumerate(projects):
        source_pages = set(project.get("source_pages") or [])
        score = sum(weight for weight, pages in evidenced if pages & source_pages)
        content = str(project.get("content") or "").casefold()
        score += sum(1 for name in mentioned if name in content)
        scored.append((-score, index, {**project, "relevance": score}))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored]


def _topic(number: int, item: dict) -> dict:
    return {
        "question_number": number,
        "requirement_id": item.get("requirement_id"),
        "kind": item.get("kind"),
        "text": item.get("text"),
        "skills": list(item.get("skills") or []),
        "mode": item.get("mode"),
    }


def pick_interview_topics(focus: list[dict], sources: dict[str, list[str]], question_numbers: list[int],
                          has_portfolio: bool) -> list[dict]:
    """Pick one strength, one weakness, then the rest of the focus order for the given question slots."""
    sources = sources or {}
    candidates = [
        item for item in focus or []
        if not (has_portfolio and item.get("status") in _EVIDENCED
                and sources.get(item.get("requirement_id")) == ["PORTFOLIO"])
    ]

    def first(evidenced: bool):
        for kind in ("REQUIRED", "PREFERRED"):
            for item in candidates:
                if item.get("kind") == kind and (item.get("status") in _EVIDENCED) == evidenced:
                    return item
        return None

    chosen = [item for item in (first(True), first(False)) if item is not None]
    chosen += [item for item in candidates if not any(item is c for c in chosen)]
    return [_topic(number, item) for number, item in zip(question_numbers, chosen)]


def jd_topics(requirements: list[dict], question_numbers: list[int]) -> list[dict]:
    """JD-only topics: REQUIRED first, then PREFERRED, without a mode."""
    ordered = [r for kind in ("REQUIRED", "PREFERRED") for r in requirements or [] if r.get("kind") == kind]
    return [_topic(number, {**item, "mode": None}) for number, item in zip(question_numbers, ordered)]
