"""Assemble the Report for a finished run (scores + highlights + LLM executive summary)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from ava_core import llm_client
from ava_core.db import Observation, Platform, Report, Score
from ava_core.funnel import FunnelStage
from ava_core.llm_client import CallContext, LLMError
from ava_core.log import get_logger
from ava_core.prompts import get_registry
from ava_core.schemas.llm_outputs import ExecutiveSummary
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ava_workers.context import RunContext

log = get_logger(__name__)


def _highlights(observations: list[Observation], ctx: RunContext) -> list[str]:
    names = {str(c.id): c.name for c in ctx.competitors} | {"brand": ctx.brand_name}
    out: list[str] = []
    winners = Counter(
        o.metrics.get("winner") or "other"
        for o in observations
        if o.stage == FunnelStage.SELECT and o.error is None
    )
    if winners:
        top = ", ".join(f"{names.get(k, k)} ({v})" for k, v in winners.most_common(5))
        out.append(f"Agents' final choices: {top}")
    hallucinations = [
        h
        for o in observations
        if o.stage == FunnelStage.READ
        for h in o.parsed.get("hallucinations", [])
    ]
    if hallucinations:
        out.append(f"{len(hallucinations)} hallucinated claims, e.g.: {hallucinations[0]}")
    blockers = Counter(
        b for o in observations if o.stage == FunnelStage.ACT for b in o.metrics.get("blockers", [])
    )
    for b, count in blockers.most_common(3):
        out.append(f"Action blocker ({count}x): {b}")
    errors = sum(1 for o in observations if o.error)
    if errors:
        out.append(f"{errors} probes failed and were excluded from scoring")
    return out


def build_report(session: Session, ctx: RunContext) -> Report:
    session.execute(delete(Report).where(Report.run_id == ctx.run_id))
    platforms = {p.id: p.key for p in session.scalars(select(Platform))}
    scores = list(session.scalars(select(Score).where(Score.run_id == ctx.run_id)))
    observations = list(
        session.scalars(select(Observation).where(Observation.run_id == ctx.run_id))
    )

    table: list[dict[str, Any]] = [
        {
            "stage": s.stage.value if s.stage else "overall",
            "platform": platforms.get(s.platform_id) if s.platform_id else "all",
            "dimension": s.dimension,
            "competitor_id": str(s.competitor_id) if s.competitor_id else None,
            "value": s.value,
            "n": s.n,
            "ci": [s.ci_low, s.ci_high],
        }
        for s in scores
    ]
    headline_scores = [r for r in table if r["dimension"] in ("stage_score", "overall")]
    highlights = _highlights(observations, ctx)

    summary: ExecutiveSummary | None = None
    try:
        summary, _ = llm_client.complete_structured(
            get_registry()
            .get("report.executive_summary")
            .render(brand_name=ctx.brand_name, scores=headline_scores, highlights=highlights),
            ExecutiveSummary,
            ctx=CallContext(purpose="summarise", run_id=ctx.run_id),
        )
    except LLMError as exc:
        log.warning("report.summary_failed", run_id=str(ctx.run_id), error=str(exc))

    report = Report(
        run_id=ctx.run_id,
        brand_id=ctx.brand_id,
        title=summary.headline if summary else f"Agent visibility report — {ctx.brand_name}",
        summary=summary.summary if summary else None,
        content={
            "scores": table,
            "highlights": highlights,
            "executive_summary": summary.model_dump() if summary else None,
        },
    )
    session.add(report)
    return report
