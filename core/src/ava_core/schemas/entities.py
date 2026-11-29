"""Pydantic DTOs for the core entities (API request/response shapes)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from ava_core.funnel import FUNNEL_ORDER, CompetitorStatus, FunnelStage, RunStatus
from ava_core.schemas.llm_outputs import PropositionProfileData


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Market ----------------------------------------------------------------


class Market(BaseModel):
    """Target market for crawling and extraction."""

    country: str | None = Field(default=None, examples=["GB"], description="ISO 3166-1 alpha-2")
    language: str | None = Field(default=None, examples=["en-GB"], description="BCP 47 tag")

    @field_validator("country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not re.fullmatch(r"[A-Za-z]{2}", v):
            raise ValueError("country must be an ISO 3166-1 alpha-2 code, e.g. GB")
        return v.upper()

    @field_validator("language")
    @classmethod
    def _language(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", v):
            raise ValueError("language must be a BCP 47 tag, e.g. en-GB or de")
        primary, *rest = v.split("-")
        return "-".join([primary.lower(), *(r.upper() if len(r) == 2 else r for r in rest)])

    @property
    def accept_language(self) -> str | None:
        if not self.language:
            return None
        primary = self.language.split("-")[0]
        return f"{self.language},{primary};q=0.9,*;q=0.5"


# --- Brand -----------------------------------------------------------------


class BrandCreate(BaseModel):
    root_url: HttpUrl = Field(examples=["https://www.example.com/"])
    market: Market | None = None
    name: str | None = Field(
        default=None, max_length=200, description="Defaults to the site's own name once extracted"
    )
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,119}$")
    description: str | None = None
    market_description: str | None = Field(default=None, max_length=120)
    aliases: list[str] = Field(default_factory=list)
    max_pages: int = Field(default=150, ge=1, le=1000)
    ingest: bool = Field(default=True, description="Start ingestion immediately")


class BrandUpdate(BaseModel):
    name: str | None = None
    root_url: HttpUrl | None = None
    market: Market | None = None
    description: str | None = None
    market_description: str | None = None
    aliases: list[str] | None = None


class BrandRead(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    primary_domain: str
    root_url: str | None
    country: str | None
    language: str | None
    description: str | None
    market_description: str | None
    aliases: list[str]
    created_at: datetime


class IngestionJobRead(ORMModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    run_id: uuid.UUID | None
    status: RunStatus
    root_url: str
    max_pages: int
    config: dict[str, Any]
    site: dict[str, Any]
    stats: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    created_at: datetime


class IngestionCreate(BaseModel):
    max_pages: int = Field(default=150, ge=1, le=1000)
    suggest_competitors: bool = True


class BrandCreated(BaseModel):
    brand: BrandRead
    ingestion: IngestionJobRead | None


# --- Page / Proposition ----------------------------------------------------


class PageRead(ORMModel):
    id: uuid.UUID
    url: str
    title: str | None
    http_status: int | None
    word_count: int | None
    signals: dict[str, Any]
    crawled_at: datetime | None


class ProfileRead(ORMModel):
    """The current PropositionProfile; `data` facts each cite their source page URLs."""

    id: uuid.UUID
    brand_id: uuid.UUID
    version: int
    is_current: bool
    source: str
    schema_version: str | None
    data: PropositionProfileData
    citation_report: dict[str, Any]
    ingestion_job_id: uuid.UUID | None
    created_at: datetime


# --- Competitor / Persona / Intent -----------------------------------------


class CompetitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domain: str | None = None
    aliases: list[str] = Field(default_factory=list)
    notes: str | None = None


class CompetitorUpdate(BaseModel):
    """Edit a competitor; set status to confirm or reject a suggestion."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    domain: str | None = None
    aliases: list[str] | None = None
    notes: str | None = None
    status: CompetitorStatus | None = None


class CompetitorRead(ORMModel):
    id: uuid.UUID
    name: str
    domain: str | None
    aliases: list[str]
    notes: str | None
    status: CompetitorStatus
    source: str
    rationale: str | None
    confidence: float | None
    evidence: list[Any]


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
