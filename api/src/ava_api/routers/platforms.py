from __future__ import annotations

from ava_core.db import AgentSpec, Platform
from ava_core.schemas.entities import AgentSpecRead, PlatformRead
from fastapi import APIRouter
from sqlalchemy import select

from ava_api.deps import DbSession

router = APIRouter(tags=["platforms"])


@router.get("/platforms", response_model=list[PlatformRead])
def list_platforms(session: DbSession) -> list[Platform]:
    return list(session.scalars(select(Platform).order_by(Platform.key)))


@router.get("/agent-specs", response_model=list[AgentSpecRead])
def list_agent_specs(session: DbSession) -> list[AgentSpec]:
    return list(session.scalars(select(AgentSpec).order_by(AgentSpec.name, AgentSpec.version)))
