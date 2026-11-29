"""Turn a run's Observations into Score rows (per stage, per platform, overall, share of voice)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from ava_core.db import AgentSpec, Observation, Score
from ava_core.funnel import FUNNEL_ORDER, FunnelStage
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ava_workers import scoring
from ava_workers.context import RunContext

SOV_STAGES = (FunnelStage.RETRIEVE, FunnelStage.SHORTLIST, FunnelStage.SELECT)


def _stage_score(values: list[float]) -> scoring.StageScore:
    if values and all(v in (0.0, 1.0) for v in values):
        return scoring.proportion_score([v == 1.0 for v in values])
    return scoring.mean_score(values)


def compute_scores(session: Session, ctx: RunContext) -> dict[FunnelStage, float]:
    session.execute(delete(Score).where(Score.run_id == ctx.run_id))
    platform_of: dict[uuid.UUID, uuid.UUID] = dict(
        session.execute(select(AgentSpec.id, AgentSpec.platform_id)).all()
    )
    observations = list(
        session.scalars(
            select(Observation).where(Observation.run_id == ctx.run_id, Observation.error.is_(None))
        )
    )
    by_stage: dict[FunnelStage, list[Observation]] = defaultdict(list)
    for obs in observations:
        by_stage[obs.stage].append(obs)

    def add(stage: FunnelStage | None, dimension: str, s: scoring.StageScore, **kw: Any) -> None:
        session.add(
            Score(
                run_id=ctx.run_id,
                brand_id=ctx.brand_id,
                stage=stage,
                dimension=dimension,
                value=s.value,
                n=s.n,
                ci_low=s.ci_low,
                ci_high=s.ci_high,
                details={"scoring_version": scoring.SCORING_VERSION, **kw.pop("details", {})},
                **kw,
            )
        )

    stage_values: dict[FunnelStage, float] = {}
    for stage in FUNNEL_ORDER:
        obs_list = by_stage.get(stage, [])
        if not obs_list:
            continue
        if stage is FunnelStage.BUILD:
            signals = obs_list[-1].metrics.get("signals", {})
            s = scoring.build_score(signals)
            add(stage, "stage_score", s, details={"signals": signals})
            stage_values[stage] = s.value
            continue

        s = _stage_score([float(o.metrics.get("value", 0.0)) for o in obs_list])
        add(stage, "stage_score", s)
        stage_values[stage] = s.value

        per_platform: dict[uuid.UUID, list[float]] = defaultdict(list)
        for o in obs_list:
            if o.agent_spec_id in platform_of:
                per_platform[platform_of[o.agent_spec_id]].append(
                    float(o.metrics.get("value", 0.0))
                )
        for platform_id, values in per_platform.items():
            add(stage, "stage_score", _stage_score(values), platform_id=platform_id)

        if stage in SOV_STAGES:
            n = len(obs_list)
            keys = ["brand", *(str(c.id) for c in ctx.competitors)]
            for key in keys:
                hits = sum(1 for o in obs_list if key in o.metrics.get("entities", []))
                sov = scoring.proportion_score([True] * hits + [False] * (n - hits))
                add(
                    stage,
                    "share_of_voice",
                    sov,
                    competitor_id=None if key == "brand" else uuid.UUID(key),
                )

    overall = scoring.overall_score(stage_values)
    add(
        None,
        "overall",
        overall,
        details={"funnel_conversion": scoring.funnel_conversion(stage_values)},
    )
    return stage_values
