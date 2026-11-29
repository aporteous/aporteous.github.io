from __future__ import annotations

from ava_core.funnel import FUNNEL_ORDER, FunnelStage
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from ava_api.deps import DbSession

router = APIRouter(tags=["meta"])


class Health(BaseModel):
    status: str


@router.get("/healthz", response_model=Health)
def healthz() -> Health:
    return Health(status="ok")


@router.get("/readyz", response_model=Health)
def readyz(session: DbSession) -> Health:
    session.execute(text("SELECT 1"))
    return Health(status="ready")


@router.get("/v1/funnel", response_model=list[FunnelStage])
def funnel() -> list[FunnelStage]:
    """The six funnel stages, in order."""
    return list(FUNNEL_ORDER)
