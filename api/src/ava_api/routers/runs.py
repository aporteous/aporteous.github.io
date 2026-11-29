"""Create runs (enqueued to the worker) and read their observations, scores and report."""

from __future__ import annotations

import uuid
from typing import Annotated

from ava_core.db import Observation, Report, Run, Score
from ava_core.funnel import FunnelStage, RunStatus
from ava_core.schemas.entities import ObservationRead, ReportRead, RunCreate, RunRead, ScoreRead
from ava_core.task_names import QUEUE_DEFAULT, RUN_PIPELINE
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from ava_api.deps import BrandDep, CeleryClient, DbSession

router = APIRouter(tags=["runs"])


def _get_run(session: DbSession, run_id: uuid.UUID) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return run


@router.post(
    "/brands/{brand_id}/runs", response_model=RunRead, status_code=status.HTTP_202_ACCEPTED
)
def create_run(body: RunCreate, brand: BrandDep, session: DbSession, celery: CeleryClient) -> Run:
    run = Run(
        brand_id=brand.id,
        status=RunStatus.QUEUED,
        stages=[s.value for s in body.stages],
        config=body.model_dump(mode="json", exclude={"stages"}),
    )
    session.add(run)
    session.flush()
    session.refresh(run)
    # Commit before enqueueing so the worker can always see the row.
    session.commit()
    try:
        result = celery.send_task(RUN_PIPELINE, args=[str(run.id)], queue=QUEUE_DEFAULT)
    except Exception as exc:
        run.status = RunStatus.FAILED
        run.error = f"enqueue failed: {exc}"
        session.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "job queue unavailable") from exc
    run.task_id = result.id
    return run


@router.get("/brands/{brand_id}/runs", response_model=list[RunRead])
def list_runs(brand: BrandDep, session: DbSession) -> list[Run]:
    return list(
        session.scalars(select(Run).where(Run.brand_id == brand.id).order_by(Run.created_at.desc()))
    )


@router.get("/runs/{run_id}", response_model=RunRead)
def get_run(run_id: uuid.UUID, session: DbSession) -> Run:
    return _get_run(session, run_id)


@router.get("/runs/{run_id}/observations", response_model=list[ObservationRead])
def list_observations(
    run_id: uuid.UUID,
    session: DbSession,
    stage: FunnelStage | None = None,
    limit: Annotated[int, Query(le=500)] = 100,
    offset: int = 0,
) -> list[Observation]:
    _get_run(session, run_id)
    query = select(Observation).where(Observation.run_id == run_id)
    if stage is not None:
        query = query.where(Observation.stage == stage)
    return list(session.scalars(query.order_by(Observation.created_at).offset(offset).limit(limit)))


@router.get("/runs/{run_id}/scores", response_model=list[ScoreRead])
def list_scores(run_id: uuid.UUID, session: DbSession) -> list[Score]:
    _get_run(session, run_id)
    return list(session.scalars(select(Score).where(Score.run_id == run_id)))


@router.get("/runs/{run_id}/report", response_model=ReportRead)
def get_report(run_id: uuid.UUID, session: DbSession) -> Report:
    report = session.scalar(select(Report).where(Report.run_id == run_id))
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report not ready")
    return report
