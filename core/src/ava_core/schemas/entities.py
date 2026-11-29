"""Pydantic DTOs for the core entities (API request/response shapes)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from ava_core.funnel import FUNNEL_ORDER, FunnelStage, RunStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Brand -----------------------------------------------------------------


class BrandCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,119}$")
    primary_domain: str = Field(min_length=3, max_length=255, examples=["example.com"])
    description: str | None = None
    market: str | None = None
    locale: str = "en-GB"
    aliases: list[str] = Field(default_factory=list)


class BrandUpdate(BaseModel):
    name: str | None = None
    primary_domain: str | None = None
    description: str | None = None
    market: str | None = None
    locale: str | None = None
    aliases: list[str] | None = None


class BrandRead(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    primary_domain: str
    description: str | None
    market: str | None
    locale: str
    aliases: list[str]
    created_at: datetime


# --- Page / Proposition ----------------------------------------------------


class PageRead(ORMModel):
    id: uuid.UUID
    url: str
    title: str | None
    http_status: int | None
    word_count: int | None
    signals: dict[str, Any]
    crawled_at: datetime | None


class PropositionProfileRead(ORMModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    version: int
    is_current: bool
    source: str
    summary: str
    category: str | None
    value_propositions: list[Any]
    target_segments: list[Any]
    differentiators: list[Any]
    proof_points: list[Any]
    pricing: dict[str, Any]
    primary_actions: list[Any]


# --- Competitor / Persona / Intent -----------------------------------------


class CompetitorCreate(BaseModel):
    name: str
    domain: str | None = None
    aliases: list[str] = Field(default_factory=list)
    notes: str | None = None


class CompetitorRead(ORMModel, CompetitorCreate):
    id: uuid.UUID


class PersonaCreate(BaseModel):
    name: str
    description: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class PersonaRead(ORMModel, PersonaCreate):
    id: uuid.UUID


class IntentCreate(BaseModel):
    text: str = Field(min_length=3)
    persona_id: uuid.UUID | None = None
    category: str = "discovery"
    target_stages: list[FunnelStage] = Field(
        default_factory=lambda: [FunnelStage.RETRIEVE, FunnelStage.SHORTLIST, FunnelStage.SELECT]
    )


class IntentRead(ORMModel, IntentCreate):
    id: uuid.UUID
    is_active: bool


# --- Platform / AgentSpec --------------------------------------------------


class PlatformRead(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    supports_web_search: bool
    is_enabled: bool


class AgentSpecRead(ORMModel):
    id: uuid.UUID
    platform_id: uuid.UUID
    name: str
    version: int
    model: str
    params: dict[str, Any]
    use_web_search: bool
    is_active: bool


# --- Run / Observation / Score / Report ------------------------------------


class RunCreate(BaseModel):
    stages: list[FunnelStage] = Field(default_factory=lambda: list(FUNNEL_ORDER))
    agent_spec_ids: list[uuid.UUID] | None = Field(
        default=None, description="Defaults to all active agent specs on enabled platforms"
    )
    samples_per_probe: int = Field(default=1, ge=1, le=10)
    seed_urls: list[HttpUrl] = Field(default_factory=list)


class RunRead(ORMModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    status: RunStatus
    stages: list[FunnelStage]
    config: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    total_cost_usd: Decimal
    created_at: datetime


class ObservationRead(ORMModel):
    id: uuid.UUID
    stage: FunnelStage
    agent_spec_id: uuid.UUID | None
    intent_id: uuid.UUID | None
    prompt_name: str | None
    prompt_version: str | None
    response_text: str | None
    citations: list[Any]
    parsed: dict[str, Any]
    brand_mentioned: bool | None
    brand_rank: int | None
    metrics: dict[str, Any]
    error: str | None


class ScoreRead(ORMModel):
    id: uuid.UUID
    stage: FunnelStage | None
    platform_id: uuid.UUID | None
    competitor_id: uuid.UUID | None
    dimension: str
    value: float
    n: int
    ci_low: float | None
    ci_high: float | None
    details: dict[str, Any]


class ReportRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    brand_id: uuid.UUID
    title: str
    summary: str | None
    content: dict[str, Any]
    created_at: datetime
