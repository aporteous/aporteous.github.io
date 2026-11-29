from __future__ import annotations

import uuid

from ava_core.db import IngestionJob
from ava_core.schemas.entities import IngestionJobRead
from fastapi import APIRouter, HTTPException, status

from ava_api.deps import DbSession

router = APIRouter(tags=["ingestion"])


@router.get("/ingestions/{job_id}", response_model=IngestionJobRead)
def get_ingestion(job_id: uuid.UUID, session: DbSession) -> IngestionJob:
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ingestion job not found")
    return job
