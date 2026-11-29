"""BUILD — is the proposition machine-legible at source?

Runs the ingestion pipeline (crawl raw + rendered HTML, extract structure, chunk and
embed, build the cited PropositionProfile) and records site-level legibility signals.
Competitor suggestions are skipped here; they belong to brand onboarding.
"""

from __future__ import annotations

from ava_core.db import Brand
from ava_core.funnel import FunnelStage, RunStatus
from ava_core.log import get_logger
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.ingestion.pipeline import IngestionOutcome, create_job, run_ingestion
from ava_workers.stages.common import clear_stage, observation

log = get_logger(__name__)
STAGE = FunnelStage.BUILD


def site_signals(outcome: IngestionOutcome) -> dict[str, float]:
    """Inputs for scoring.build_score — each value in 0-1."""
    ok = [p for p in outcome.pages if p.ok]
    n = len(ok) or 1
    allowed = outcome.site.ai_agents_allowed if outcome.site else {}
    measured = [p for p in ok if p.js_dependent is not None]
    return {
        "structured_data": sum(p.has_jsonld for p in ok) / n,
        "meta_description": sum(p.has_meta_description for p in ok) / n,
        "single_h1": sum(p.h1_count == 1 for p in ok) / n,
        "substantive_text": sum(p.word_count >= 150 for p in ok) / n,
        "server_rendered": (
            sum(not p.js_dependent for p in measured) / len(measured) if measured else 1.0
        ),
        "ai_crawlers_allowed": (sum(allowed.values()) / len(allowed)) if allowed else 1.0,
        "llms_txt": 1.0 if outcome.site and outcome.site.llms_txt_found else 0.0,
        "proposition_completeness": outcome.profile_completeness or 0.0,
    }


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    brand = session.get(Brand, ctx.brand_id)
    assert brand is not None
    job = create_job(
        session,
        brand,
        max_pages=ctx.config.get("max_pages"),
        run_id=ctx.run_id,
        suggest_competitors=False,
    )
    session.commit()  # the pipeline uses its own sessions

    outcome = run_ingestion(job.id)
    log.info(
        "build.ingested", run_id=str(ctx.run_id), status=outcome.status, pages=len(outcome.pages)
    )
    if outcome.status is RunStatus.FAILED and not any(p.ok for p in outcome.pages):
        session.add(observation(ctx, STAGE, error=outcome.error or "ingestion failed"))
        return
    session.add(
        observation(
            ctx,
            STAGE,
            parsed={
                "ingestion_job_id": str(job.id),
                "site": outcome.site.model_dump(mode="json") if outcome.site else None,
                "pages_crawled": len(outcome.pages),
                "js_dependent_urls": [p.url for p in outcome.pages if p.js_dependent],
                "warnings": outcome.warnings,
                "profile_error": outcome.error,
            },
            metrics={"signals": site_signals(outcome)},
        )
    )
