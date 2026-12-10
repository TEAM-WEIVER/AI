"""Skill name normalization over `models.skill_graph`.

Lookup keys ignore case, full-width forms, spaces, dots, hyphens, underscores and
slashes, so "Spring Boot", "springboot" and "spring-boot" meet, while "C++" and
"C#" keep their symbols. Names missing from the graph keep their own spelling
(only whitespace is tidied) instead of being title-cased.
"""
import re
import unicodedata
from typing import NamedTuple

from models.skill_graph import IT_SKILL_GRAPH

_KEY_STRIP = re.compile(r"[\s.\-_/·]+")


class SkillMatch(NamedTuple):
    canonical: str
    category: str


def skill_key(name) -> str:
    """Comparison key for a skill name or a stretch of text."""
    return _KEY_STRIP.sub("", unicodedata.normalize("NFKC", str(name or "")).lower())


def _index(graph):
    by_key, keys_of = {}, {}
    for alias, canonical in graph["aliases"].items():
        key = skill_key(alias)
        if not key:
            continue
        if by_key.get(key, canonical) != canonical:
            raise ValueError(f"skill alias key {key!r} maps to {by_key[key]!r} and {canonical!r}")
        by_key[key] = canonical
        keys_of.setdefault(canonical, set()).add(key)
    for canonical in graph["relations"]:
        key = skill_key(canonical)
        by_key.setdefault(key, canonical)
        keys_of.setdefault(canonical, set()).add(key)
    return by_key, keys_of


_BY_KEY, _KEYS_OF = _index(IT_SKILL_GRAPH)


def lookup_skill(name) -> SkillMatch | None:
    """Canonical name and category for a known skill, else None. "LLM APIs" falls back to "LLM API"."""
    key = skill_key(name)
    canonical = _BY_KEY.get(key)
    if canonical is None and len(key) > 3 and key.endswith("s"):
        canonical = _BY_KEY.get(key[:-1])
    if canonical is None:
        return None
    return SkillMatch(canonical, IT_SKILL_GRAPH["relations"][canonical]["category"])


def split_skill_names(name) -> list[str]:
    """Split "Unix/Linux" or "Java, Spring" into parts when the whole is unknown and a part is known."""
    text = str(name or "").strip()
    if not text or lookup_skill(text):
        return [text] if text else []
    parts = [p.strip() for p in re.split(r"[/,]", text) if p.strip()]
    if len(parts) > 1 and any(lookup_skill(p) for p in parts):
        return parts
    return [text]


def canonical_skill(name) -> str | None:
    """Canonical name for a known skill; unknown names keep their spelling (whitespace tidied)."""
    match = lookup_skill(name)
    if match:
        return match.canonical
    cleaned = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(name or ""))).strip()
    return cleaned or None


def skill_keys(name) -> set[str]:
    """Every lookup key (canonical and aliases) of a skill, or the name's own key if unknown."""
    match = lookup_skill(name)
    if match:
        return set(_KEYS_OF[match.canonical])
    key = skill_key(name)
    return {key} if key else set()


def related_tags(canonical: str) -> list[str]:
    info = IT_SKILL_GRAPH["relations"].get(canonical) or {}
    return list(info.get("tags", []))


class normalize:
    @staticmethod
    def IT_skills(keywords) -> tuple[list[str], list[str]]:
        """Return (canonical tags, searchable tags) in first-seen order without duplicates.

        Canonical tags are the keywords mapped to graph names. Searchable tags add each
        skill's related tags for keyword matching.
        """
        canonical_tags, searchable_index_tags, seen, seen_search = [], [], set(), set()

        def add(target, seen_keys, tag):
            key = skill_key(tag)
            if key and key not in seen_keys:
                seen_keys.add(key)
                target.append(tag)

        for keyword in keywords or []:
            if not isinstance(keyword, str):
                continue
            for part in split_skill_names(keyword):
                canonical = canonical_skill(part)
                if not canonical:
                    continue
                add(canonical_tags, seen, canonical)
                add(searchable_index_tags, seen_search, canonical)
                for tag in related_tags(canonical):
                    add(searchable_index_tags, seen_search, canonical_skill(tag))
        return canonical_tags, searchable_index_tags
