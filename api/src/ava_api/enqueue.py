"""Enqueue worker tasks by name (the API never imports worker code)."""

from __future__ import annotations

from ava_core.db import IngestionJob
from ava_core.funnel import RunStatus
from ava_core.task_names import INGEST_BRAND, QUEUE_CRAWL
from celery import Celery
from fastapi import HTTPException, status
from sqlalchemy.orm import Session


def enqueue_ingestion(session: Session, celery: Celery, job: IngestionJob) -> None:
    # Commit first so the worker can always see the job row.
    session.commit()
    try:
        result = celery.send_task(INGEST_BRAND, args=[str(job.id)], queue=QUEUE_CRAWL)
    except Exception as exc:
        job.status = RunStatus.FAILED
        job.error = f"enqueue failed: {exc}"
        session.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "job queue unavailable") from exc
    job.task_id = result.id
