"""Celery tasks: a run is a chain of per-stage tasks followed by `finalize`.

    run_pipeline(run_id)
      └─ chain(run_stage(build) → run_stage(retrieve) → ... → finalize) ⟶ on error: mark_failed

Each stage commits its own observations, so a crashed worker re-runs only the
stage it was on (tasks are acks_late + idempotent via clear_stage).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from ava_core.db import IngestionJob, LLMCall, Observation, Run, session_scope
from ava_core.funnel import FUNNEL_ORDER, FunnelStage, RunStatus
from ava_core.log import get_logger
from ava_core.task_names import INGEST_BRAND, QUEUE_CRAWL, QUEUE_DEFAULT, QUEUE_LLM, RUN_PIPELINE
from celery import chain
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from ava_workers.aggregate import compute_scores
from ava_workers.celery_app import app
from ava_workers.context import load_context
from ava_workers.ingestion.pipeline import run_ingestion
from ava_workers.report import build_report
from ava_workers.stages import STAGES

log = get_logger(__name__)


@app.task(name=RUN_PIPELINE)
def run_pipeline(run_id: str) -> str:
    with session_scope() as session:
        run = session.get(Run, uuid.UUID(run_id))
        if run is None:
            raise LookupError(f"run {run_id} not found")
        if run.status not in (RunStatus.QUEUED, RunStatus.RUNNING):
            log.info("pipeline.skip", run_id=run_id, status=run.status)
            return run_id
        run.status = RunStatus.RUNNING
        run.started_at = run.started_at or datetime.now(UTC)
        wanted = {FunnelStage(s) for s in run.stages}

    steps = [
        run_stage.si(run_id, stage.value).set(
            queue=QUEUE_CRAWL if stage is FunnelStage.BUILD else QUEUE_LLM
        )
        for stage in FUNNEL_ORDER
        if stage in wanted
    ]
    workflow = chain(*steps, finalize.si(run_id).set(queue=QUEUE_DEFAULT))
    workflow.apply_async(link_error=mark_failed.s().set(queue=QUEUE_DEFAULT))
    log.info(
        "pipeline.started", run_id=run_id, stages=[s.value for s in FUNNEL_ORDER if s in wanted]
    )
    return run_id


@app.task(
    name="ava.run_stage",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=3,
)
def run_stage(run_id: str, stage: str) -> None:
    with session_scope() as session:
        ctx = load_context(session, uuid.UUID(run_id))
        log.info(
            "stage.start",
            run_id=run_id,
            stage=stage,
            agents=len(ctx.agents),
            intents=len(ctx.intents),
        )
        STAGES[FunnelStage(stage)](session, ctx)
    log.info("stage.done", run_id=run_id, stage=stage)


@app.task(name="ava.finalize")
def finalize(run_id: str) -> None:
    rid = uuid.UUID(run_id)
    with session_scope() as session:
        ctx = load_context(session, rid)
        compute_scores(session, ctx)
        session.flush()
        build_report(session, ctx)

        run = session.get(Run, rid)
        assert run is not None
        run.prompt_versions = {
            str(name): version
            for name, version in session.execute(
                select(Observation.prompt_name, func.max(Observation.prompt_version))
                .where(Observation.run_id == rid, Observation.prompt_name.is_not(None))
                .group_by(Observation.prompt_name)
            )
        }
        run.total_cost_usd = session.scalar(
            select(func.coalesce(func.sum(LLMCall.cost_usd), 0)).where(LLMCall.run_id == rid)
        ) or Decimal(0)
        run.finished_at = datetime.now(UTC)
        total, failed = session.execute(
            select(func.count(), func.count(Observation.error)).where(Observation.run_id == rid)
        ).one()
        if total and failed == total:
            first = session.scalar(
                select(Observation.error).where(Observation.run_id == rid).limit(1)
            )
            run.status = RunStatus.FAILED
            run.error = f"all {total} probes failed; first error: {first}"[:4000]
        else:
            run.status = RunStatus.SUCCEEDED
    log.info("pipeline.finished", run_id=run_id, probes=total, failed=failed)


@app.task(name="ava.mark_failed")
def mark_failed(request: Any, exc: BaseException, traceback: Any) -> None:
    """Errback for the stage chain. Every task in the chain takes run_id as its first arg."""
    run_id = request.args[0] if request and request.args else None
    log.error("pipeline.failed", run_id=run_id, error=str(exc))
    if run_id is None:
        return
    with session_scope() as session:
        run = session.get(Run, uuid.UUID(run_id))
        if run is not None and run.status != RunStatus.SUCCEEDED:
            run.status = RunStatus.FAILED
            run.error = f"{type(exc).__name__}: {exc}"[:4000]
            run.finished_at = datetime.now(UTC)


@app.task(name=INGEST_BRAND, soft_time_limit=3600, time_limit=3900)
def ingest_brand(job_id: str) -> str:
    """Crawl + extract for a brand (POST /v1/brands, POST /v1/brands/{id}/ingestions)."""
    jid = uuid.UUID(job_id)
    with session_scope() as session:
        job = session.get(IngestionJob, jid)
        if job is None:
            raise LookupError(f"ingestion job {job_id} not found")
        if job.status in (RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED):
            log.info("ingest.skip", job_id=job_id, status=job.status)  # redelivered after finishing
            return job_id
    outcome = run_ingestion(jid)
    return outcome.status.value
