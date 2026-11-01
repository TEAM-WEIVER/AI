"""Bounded, source-backed candidate selection for the interview planner."""
from copy import deepcopy
import hashlib
import json
import re

from pydantic import ValidationError

from models.portfolio import PortfolioQuestionChoice
from modules.portfolio_context import ensure_context_budget, PortfolioContextTooLarge
from modules.portfolio_starters import question_ok, usable_title


FLOW_VERSION = "mixed_portfolio_v1"
CONTEXT_RADIUS = 240


def _page_texts(candidate):
    text = candidate["project_text"]
    matches = list(re.finditer(r'(?:\A|\n\n)<page n="(\d+)">\n(.*?)\n</page>(?=\n\n<page n="\d+">\n|\Z)', text, re.S))
    if matches:
        numbers = [int(m.group(1)) for m in matches]
        if numbers != candidate["source_pages"]:
            return {}
        return {int(m.group(1)): m.group(2) for m in matches}
    # Compatibility with a single plain-text group; production PDFs use page wrappers.
    if len(candidate["source_pages"]) == 1 and '<page n="' not in text:
        return {candidate["source_pages"][0]: text}
    return {}


def _evidence_location(pages, item):
    page = pages.get(item["page"])
    if page is None:
        return None
    digest = item.get("text_sha256")
    if digest is not None and digest != hashlib.sha256(page.encode("utf-8")).hexdigest():
        return None
    start, end = item.get("start"), item.get("end")
    if start is not None or end is not None:
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(page):
            return None
        if page[start:end] != item["quote"]:
            return None
    else:
        start = page.find(item["quote"])
        if start < 0:
            return None
        end = start + len(item["quote"])
    return page, start, end


def valid_candidate(candidate):
    """Reject broken references, without mistaking role clarification for low quality."""
    if not isinstance(candidate, dict):
        return False
    text = candidate.get("project_text")
    title = candidate.get("project_title")
    pages = candidate.get("source_pages")
    evidence = candidate.get("evidence")
    reason = candidate.get("selection_reason")
    if (candidate.get("source_kind") != "pdf" or candidate.get("kind") not in {"project", "unassigned"}
            or not isinstance(candidate.get("starter_id"), str) or not candidate["starter_id"]
            or len(candidate["starter_id"]) > 36
            or not isinstance(text, str) or not text.strip() or not usable_title(title)
            or not question_ok(candidate.get("question")) or not isinstance(reason, dict)
            or candidate.get("purpose") not in {"rationale", "knowing_use", "depth", "tradeoff"}
            or not isinstance(pages, list) or not pages
            or any(type(p) is not int or not 1 <= p <= 30 for p in pages)
            or not isinstance(evidence, list) or not 1 <= len(evidence) <= 9):
        return False
    reference = reason.get("project_reference", {})
    if (not isinstance(reference, dict) or reference.get("label") != title
            or reference.get("kind") not in {"source_name", "descriptive_title"}):
        return False
    ids = set()
    source_pages = _page_texts(candidate)
    for item in evidence:
        if (not isinstance(item, dict) or not isinstance(item.get("source_id"), str) or not item["source_id"]
                or item["source_id"] in ids or type(item.get("page")) is not int or item["page"] not in pages
                or not isinstance(item.get("quote"), str) or not item["quote"].strip()
                or _evidence_location(source_pages, item) is None):
            return False
        ids.add(item["source_id"])
    title_ids = reference.get("source_ids")
    return (isinstance(title_ids, list) and bool(title_ids)
            and all(isinstance(i, str) and i in ids for i in title_ids))


def eligible_candidates(candidates):
    valid = [deepcopy(c) for c in candidates if valid_candidate(c)]
    projects = [c for c in valid if c["kind"] == "project"]
    return projects or valid


def candidate_payload(candidate):
    pages = _page_texts(candidate)
    evidence = []
    for item in candidate["evidence"]:
        text, start, end = _evidence_location(pages, item)
        evidence.append({"source_id": item["source_id"], "page": item["page"], "quote": item["quote"],
            "surrounding_context": text[max(0, start-CONTEXT_RADIUS):end+CONTEXT_RADIUS]})
    reason = candidate["selection_reason"]
    return {"starter_question_id": candidate["starter_id"], "project_title": candidate["project_title"],
        "question": candidate["question"], "purpose": candidate["purpose"], "evidence": evidence,
        "question_intent": reason.get("question_intent"), "usage_scope": reason.get("usage_scope"),
        "fallback_reason": reason.get("fallback_reason"), "warning_pages": candidate.get("warning_pages", [])}


class PortfolioQuestionPlanner:
    """One selection call for multiple valid candidates; no per-project calls."""
    def __init__(self, generator=None):
        self.generate = generator

    def _call(self, **inputs):
        if self.generate is not None:
            return self.generate(**inputs)
        import dspy
        from modules.llm import use_portfolio_selection_lm
        from signatures.interview import PortfolioQuestionSelectionSignature
        with use_portfolio_selection_lm(), dspy.context(adapter=dspy.JSONAdapter()):
            return dspy.Predict(PortfolioQuestionSelectionSignature)(**inputs, config={"cache": False})

    def forward(self, candidates, *, role="", job=""):
        candidates = eligible_candidates(candidates)
        metadata = {"candidate_ids": [c["starter_id"] for c in candidates]}
        if not candidates:
            return {"starters": [], "selection": {**metadata, "strategy": "no_valid_portfolio"}}
        if len(candidates) == 1:
            return {"starters": candidates, "selection": {**metadata, "strategy": "single_candidate"}}
        payload = json.dumps([candidate_payload(c) for c in candidates], ensure_ascii=False)
        try:
            ensure_context_budget(payload, role, job)
        except PortfolioContextTooLarge:
            return self._fallback(candidates, metadata, "context_budget")
        try:
            result = self._call(role=role, job=job, candidates=payload)
        except Exception:
            return self._fallback(candidates, metadata, "provider_error")
        try:
            raw = getattr(result, "choice", None)
            if hasattr(raw, "model_dump"):
                raw = raw.model_dump()
            choice = PortfolioQuestionChoice.model_validate(raw)
            selected = next(c for c in candidates if c["starter_id"] == choice.starter_question_id)
            allowed = {e["source_id"] for e in selected["evidence"]}
            if (not choice.reason.strip() or len(set(choice.evidence_ids)) != len(choice.evidence_ids)
                    or not set(choice.evidence_ids) <= allowed):
                raise ValueError("Invalid selection evidence")
        except (ValidationError, TypeError, ValueError, StopIteration):
            return self._fallback(candidates, metadata, "invalid_selection")
        return {"starters": [selected], "selection": {**metadata, "strategy": "planner",
            "reason": choice.reason.strip(), "evidence_ids": choice.evidence_ids}}

    @staticmethod
    def _fallback(candidates, metadata, reason):
        # Input order is stable (page then group ID); retries do not introduce randomness.
        return {"starters": candidates[:1], "selection": {**metadata,
            "strategy": "deterministic_fallback", "fallback_reason": reason}}
