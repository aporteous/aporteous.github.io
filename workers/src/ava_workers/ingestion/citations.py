"""Enforce "every fact cites the page URL it came from" on PropositionProfileData (pure)."""

from __future__ import annotations

import re
from typing import Literal

from ava_core.schemas.llm_outputs import (
    LIST_FACTS,
    SCALAR_FACTS,
    CitedFact,
    PropositionProfileData,
)
from ava_core.urls import normalise_url
from pydantic import BaseModel

_WS = re.compile(r"\s+")
_QUOTES = str.maketrans({chr(0x201C): '"', chr(0x201D): '"', chr(0x2018): "'", chr(0x2019): "'"})


class CitationIssue(BaseModel):
    field: str
    value: str
    problem: Literal["unknown_url", "no_valid_source", "quote_not_found"]
    detail: str | None = None


class CitationReport(BaseModel):
    facts_total: int
    facts_kept: int
    issues: list[CitationIssue]


def _norm_text(text: str) -> str:
    return _WS.sub(" ", text.translate(_QUOTES)).strip().casefold()


def _check(
    fact: CitedFact,
    field: str,
    allowed: dict[str, str],
    texts: dict[str, str],
    issues: list[CitationIssue],
) -> CitedFact | None:
    valid: list[str] = []
    for url in fact.source_urls:
        key = normalise_url(url)
        if key is not None and key in allowed:
            if allowed[key] not in valid:
                valid.append(allowed[key])
        else:
            issues.append(
                CitationIssue(field=field, value=fact.value, problem="unknown_url", detail=url)
            )
    if not valid:
        issues.append(CitationIssue(field=field, value=fact.value, problem="no_valid_source"))
        return None
    if fact.quote:
        quote = _norm_text(fact.quote).strip("\"'. ")
        cited_texts = [texts[u] for u in valid if u in texts]
        if cited_texts and not any(quote in _norm_text(t) for t in cited_texts):
            issues.append(
                CitationIssue(
                    field=field, value=fact.value, problem="quote_not_found", detail=fact.quote
                )
            )
    return fact.model_copy(update={"source_urls": valid})


def validate_citations(
    profile: PropositionProfileData, page_texts: dict[str, str]
) -> tuple[PropositionProfileData, CitationReport]:
    """Rewrite citations to stored page URLs; drop facts with no citable source.

    `page_texts` maps each crawled page URL to its text. Facts whose quote cannot be
    found on the cited page are kept but reported (the model may have paraphrased).
    """
    allowed = {k: url for url in page_texts if (k := normalise_url(url)) is not None}
    issues: list[CitationIssue] = []
    update: dict[str, object] = {}
    total = kept = 0
    for field in SCALAR_FACTS:
        fact = getattr(profile, field)
        if fact is not None:
            total += 1
            checked = _check(fact, field, allowed, page_texts, issues)
            kept += checked is not None
            update[field] = checked
    for field in LIST_FACTS:
        facts: list[CitedFact] = getattr(profile, field)
        total += len(facts)
        checked_list = [c for f in facts if (c := _check(f, field, allowed, page_texts, issues))]
        kept += len(checked_list)
        update[field] = checked_list
    return profile.model_copy(update=update), CitationReport(
        facts_total=total, facts_kept=kept, issues=issues
    )


COMPLETENESS_FIELDS = (
    "summary",
    "category",
    "value_propositions",
    "products_and_services",
    "pricing",
    "delivery",
    "returns",
    "primary_actions",
)


def completeness(profile: PropositionProfileData) -> float:
    return sum(1 for f in COMPLETENESS_FIELDS if getattr(profile, f)) / len(COMPLETENESS_FIELDS)


def cited_urls(profile: PropositionProfileData) -> set[str]:
    urls: set[str] = set()
    for field in SCALAR_FACTS:
        fact = getattr(profile, field)
        if fact is not None:
            urls.update(fact.source_urls)
    for field in LIST_FACTS:
        for fact in getattr(profile, field):
            urls.update(fact.source_urls)
    return urls
