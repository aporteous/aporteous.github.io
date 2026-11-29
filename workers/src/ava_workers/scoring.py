"""Pure scoring functions: observations -> 0-100 stage scores with Wilson intervals.

Kept free of DB/LLM code so it is trivially unit-testable. Formulas are documented
in CLAUDE.md; change them here and bump SCORING_VERSION.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ava_core.funnel import FUNNEL_ORDER, FunnelStage
from pydantic import BaseModel

SCORING_VERSION = "2026.11.2"  # .2: Build adds server_rendered (JS dependence)

# Weight of each stage in the overall score (sum = 1).
STAGE_WEIGHTS: dict[FunnelStage, float] = {
    FunnelStage.BUILD: 0.10,
    FunnelStage.RETRIEVE: 0.20,
    FunnelStage.READ: 0.20,
    FunnelStage.SHORTLIST: 0.20,
    FunnelStage.SELECT: 0.20,
    FunnelStage.ACT: 0.10,
}

# Build: weights of site-level machine-legibility signals.
BUILD_SIGNAL_WEIGHTS: dict[str, float] = {
    "structured_data": 0.20,
    "meta_description": 0.10,
    "single_h1": 0.05,
    "substantive_text": 0.15,
    "server_rendered": 0.15,  # key content present without JS (most AI crawlers don't run JS)
    "ai_crawlers_allowed": 0.20,
    "llms_txt": 0.05,
    "proposition_completeness": 0.10,
}


class StageScore(BaseModel):
    value: float  # 0-100
    n: int
    ci_low: float | None = None
    ci_high: float | None = None


def wilson(successes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion, returned on a 0-100 scale."""
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(max(0.0, centre - half) * 100, 2), round(min(1.0, centre + half) * 100, 2))


def proportion_score(flags: Sequence[bool]) -> StageScore:
    n = len(flags)
    if n == 0:
        return StageScore(value=0.0, n=0)
    k = sum(flags)
    low, high = wilson(k, n)
    return StageScore(value=round(100 * k / n, 2), n=n, ci_low=low, ci_high=high)


def mean_score(values: Sequence[float]) -> StageScore:
    """Mean of 0-1 values (e.g. judge scores), on a 0-100 scale; normal-approx CI."""
    n = len(values)
    if n == 0:
        return StageScore(value=0.0, n=0)
    mean = sum(values) / n
    if n > 1:
        sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
        half = 1.96 * sd / math.sqrt(n)
        low, high = max(0.0, mean - half), min(1.0, mean + half)
    else:
        low = high = mean
    return StageScore(
        value=round(mean * 100, 2), n=n, ci_low=round(low * 100, 2), ci_high=round(high * 100, 2)
    )


def build_score(signals: dict[str, float]) -> StageScore:
    """signals: each value in 0-1 (share of pages, or a boolean as 0/1)."""
    total = sum(
        BUILD_SIGNAL_WEIGHTS[k] * max(0.0, min(1.0, signals.get(k, 0.0)))
        for k in BUILD_SIGNAL_WEIGHTS
    )
    return StageScore(value=round(total * 100, 2), n=1)


def retrieve_value(cited_brand: bool, mentioned: bool) -> float:
    """Per-observation Retrieve value: being cited matters more than being named."""
    return 0.6 * cited_brand + 0.4 * mentioned


def shortlist_value(rank: int | None, list_len: int) -> float:
    """1.0 for rank 1, decaying linearly to 0.5 for last place; 0 if absent."""
    if rank is None or list_len <= 0:
        return 0.0
    if list_len == 1:
        return 1.0
    return 1.0 - 0.5 * (rank - 1) / (list_len - 1)


def overall_score(stage_scores: dict[FunnelStage, float]) -> StageScore:
    """Weighted mean of the stages that were measured (weights renormalised)."""
    present = {s: v for s, v in stage_scores.items() if s in STAGE_WEIGHTS}
    if not present:
        return StageScore(value=0.0, n=0)
    weight = sum(STAGE_WEIGHTS[s] for s in present)
    value = sum(STAGE_WEIGHTS[s] * v for s, v in present.items()) / weight
    return StageScore(value=round(value, 2), n=len(present))


def funnel_conversion(stage_scores: dict[FunnelStage, float]) -> float:
    """Product of stage scores as probabilities: rough end-to-end 'found → chosen → acted' rate."""
    product = 1.0
    for stage in FUNNEL_ORDER:
        if stage in stage_scores:
            product *= stage_scores[stage] / 100
    return round(product * 100, 2)
