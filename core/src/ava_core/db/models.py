"""ORM models for the core entities.

Entities: Brand, Page, PropositionProfile, Competitor, Persona, Intent, Platform,
AgentSpec, Run, Observation, Score, Report — plus supporting tables: LLMCall (the
audit log written by `ava_core.llm_client`), IngestionJob (one crawl+extract of a
brand's site) and PageChunk (embedded text chunks for retrieval).

Any change here needs an Alembic migration in api/migrations/versions.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sql,  # aliased: Intent has a column named `text`
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ava_core.db.base import Base, Timestamps, UUIDPk
from ava_core.funnel import CompetitorStatus, FunnelStage, RunStatus

# Must match the embedding model output (text-embedding-3-small = 1536).
# Changing it requires a migration that re-creates the vector columns.
EMBEDDING_DIM = 1536


def _enum_values(enum_cls: type[FunnelStage] | type[RunStatus]) -> list[str]:
    return [m.value for m in enum_cls]


funnel_stage_enum = Enum(
    FunnelStage, name="funnel_stage", values_callable=_enum_values, create_type=False
)
run_status_enum = Enum(
    RunStatus, name="run_status", values_callable=_enum_values, create_type=False
)


def _fk(target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> Mapped[Any]:
    return mapped_column(ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True)


# --------------------------------------------------------------------------- brand & content


class Brand(UUIDPk, Timestamps, Base):
    """A customer company/proposition being measured."""

    __tablename__ = "brands"

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    primary_domain: Mapped[str] = mapped_column(String(255))
    root_url: Mapped[str | None] = mapped_column(Text, comment="Where ingestion starts")
    country: Mapped[str | None] = mapped_column(String(2), comment="ISO 3166-1 alpha-2")
    language: Mapped[str | None] = mapped_column(String(35), comment="BCP 47, e.g. en-GB")
    description: Mapped[str | None] = mapped_column(Text)
    market_description: Mapped[str | None] = mapped_column(
        String(120), comment="Free text, e.g. 'UK SME accounting'"
    )
    aliases: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))

    pages: Mapped[list[Page]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    competitors: Mapped[list[Competitor]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    personas: Mapped[list[Persona]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    intents: Mapped[list[Intent]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    proposition_profiles: Mapped[list[PropositionProfile]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    runs: Mapped[list[Run]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )


class Page(UUIDPk, Timestamps, Base):
    """A crawled page on the brand's own web estate (Build stage input)."""

    __tablename__ = "pages"
    __table_args__ = (
        UniqueConstraint("brand_id", "url", name="uq_pages_brand_id_url"),
        Index(
            "ix_pages_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    last_run_id: Mapped[uuid.UUID | None] = _fk("runs.id", nullable=True, ondelete="SET NULL")
    ingestion_job_id: Mapped[uuid.UUID | None] = _fk(
        "ingestion_jobs.id", nullable=True, ondelete="SET NULL"
    )
    url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    page_type: Mapped[str | None] = mapped_column(
        String(32), comment="home | category | product | pricing | delivery | returns | ..."
    )
    discovered_via: Mapped[str | None] = mapped_column(String(16), comment="seed | link | sitemap")
    # Raw server HTML (what non-JS crawlers see) vs browser-rendered DOM. Deferred: large.
    raw_html: Mapped[str | None] = mapped_column(Text, deferred=True)
    rendered_html: Mapped[str | None] = mapped_column(Text, deferred=True)
    raw_word_count: Mapped[int | None] = mapped_column(Integer)
    js_dependent: Mapped[bool | None] = mapped_column(
        Boolean, comment="Key content only appears after JS rendering"
    )
    js_only_signals: Mapped[list[Any]] = mapped_column(
        server_default=sql("'[]'::jsonb"), comment="Which key signals are JS-only"
    )
    meta: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="meta/OG/twitter tags, hreflang, lang"
    )
    schema_entities: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"),
        comment="schema.org entities of interest by @type (Product, Offer, FAQPage, ...)",
    )
    title: Mapped[str | None] = mapped_column(Text)
    meta_description: Mapped[str | None] = mapped_column(Text)
    text_content: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    word_count: Mapped[int | None] = mapped_column(Integer)
    structured_data: Mapped[list[Any]] = mapped_column(
        server_default=sql("'[]'::jsonb"), comment="Parsed JSON-LD blocks"
    )
    signals: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"),
        comment="Machine-legibility signals (robots meta, headings, OG tags, ...)",
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    crawled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    brand: Mapped[Brand] = relationship(back_populates="pages")


class PropositionProfile(UUIDPk, Timestamps, Base):
    """The brand's customer proposition as ground truth (extracted, then human-editable).

    Read-stage fidelity is judged against the current profile.
    """

    __tablename__ = "proposition_profiles"
    __table_args__ = (
        UniqueConstraint("brand_id", "version", name="uq_proposition_profiles_brand_id_version"),
        Index(
            "uq_proposition_profiles_one_current",
            "brand_id",
            unique=True,
            postgresql_where=sql("is_current"),
        ),
    )

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    run_id: Mapped[uuid.UUID | None] = _fk("runs.id", nullable=True, ondelete="SET NULL")
    ingestion_job_id: Mapped[uuid.UUID | None] = _fk(
        "ingestion_jobs.id", nullable=True, ondelete="SET NULL"
    )
    version: Mapped[int] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    source: Mapped[str] = mapped_column(String(32), server_default="extracted")  # or "human"
    summary: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(200))
    value_propositions: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    target_segments: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    differentiators: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    proof_points: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    pricing: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))
    primary_actions: Mapped[list[Any]] = mapped_column(
        server_default=sql("'[]'::jsonb"), comment="e.g. buy, book demo, get quote"
    )
    source_page_ids: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    data: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"),
        comment="Canonical cited profile (PropositionProfileData); columns above are a flat view",
    )
    schema_version: Mapped[str | None] = mapped_column(String(16))
    citation_report: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="Dropped/unverified citations"
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))

    brand: Mapped[Brand] = relationship(back_populates="proposition_profiles")


class Competitor(UUIDPk, Timestamps, Base):
    __tablename__ = "competitors"
    __table_args__ = (
        UniqueConstraint("brand_id", "name", name="uq_competitors_brand_id_name"),
        CheckConstraint("status IN ('suggested', 'confirmed', 'rejected')", name="status"),
    )

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    ingestion_job_id: Mapped[uuid.UUID | None] = _fk(
        "ingestion_jobs.id", nullable=True, ondelete="SET NULL"
    )
    name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str | None] = mapped_column(String(255))
    aliases: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16),
        server_default=CompetitorStatus.CONFIRMED.value,
        comment="suggested (by competitor_finder, awaiting user) | confirmed | rejected",
    )
    source: Mapped[str] = mapped_column(String(32), server_default="user")
    rationale: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    evidence: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))

    brand: Mapped[Brand] = relationship(back_populates="competitors")


class Persona(UUIDPk, Timestamps, Base):
    """A simulated customer on whose behalf an agent is acting."""

    __tablename__ = "personas"
    __table_args__ = (UniqueConstraint("brand_id", "name", name="uq_personas_brand_id_name"),)

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))

    brand: Mapped[Brand] = relationship(back_populates="personas")


class Intent(UUIDPk, Timestamps, Base):
    """A customer need/task posed to an agent, e.g. 'best payroll app for a 10-person café'."""

    __tablename__ = "intents"

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    persona_id: Mapped[uuid.UUID | None] = _fk("personas.id", nullable=True, ondelete="SET NULL")
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(
        String(32), server_default="discovery", comment="discovery | comparison | branded | task"
    )
    target_stages: Mapped[list[Any]] = mapped_column(
        server_default=sql("'[]'::jsonb"), comment="FunnelStage values this intent probes"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=sql("true"))

    brand: Mapped[Brand] = relationship(back_populates="intents")
    persona: Mapped[Persona | None] = relationship()


class IngestionJob(UUIDPk, Timestamps, Base):
    """One crawl + extraction of a brand's site (standalone, or as a run's Build stage)."""

    __tablename__ = "ingestion_jobs"

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    run_id: Mapped[uuid.UUID | None] = _fk("runs.id", nullable=True, ondelete="SET NULL")
    status: Mapped[RunStatus] = mapped_column(
        run_status_enum, server_default=RunStatus.QUEUED.value, index=True
    )
    root_url: Mapped[str] = mapped_column(Text)
    max_pages: Mapped[int] = mapped_column(Integer, server_default=sql("150"))
    config: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="market, suggest_competitors, ..."
    )
    site: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="robots, sitemaps, feeds, llms.txt"
    )
    stats: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="pages by type, js-dependent, chunks, warnings"
    )
    task_id: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class PageChunk(UUIDPk, Base):
    """A heading-aware text chunk of a Page, embedded for retrieval (pgvector)."""

    __tablename__ = "page_chunks"
    __table_args__ = (
        UniqueConstraint("page_id", "chunk_index", name="uq_page_chunks_page_id_chunk_index"),
        Index(
            "ix_page_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    page_id: Mapped[uuid.UUID] = _fk("pages.id")
    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    chunk_index: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    token_estimate: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))


# --------------------------------------------------------------------------- agents


class Platform(UUIDPk, Timestamps, Base):
    """An AI provider/surface: openai, anthropic, gemini, azure_openai, perplexity."""

    __tablename__ = "platforms"

    key: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    supports_web_search: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    is_enabled: Mapped[bool] = mapped_column(Boolean, server_default=sql("true"))

    agent_specs: Mapped[list[AgentSpec]] = relationship(back_populates="platform")


class AgentSpec(UUIDPk, Timestamps, Base):
    """A concrete agent configuration we probe: platform + model + params + tools."""

    __tablename__ = "agent_specs"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_agent_specs_name_version"),)

    platform_id: Mapped[uuid.UUID] = _fk("platforms.id", ondelete="RESTRICT")
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, server_default=sql("1"))
    model: Mapped[str] = mapped_column(String(200), comment="LiteLLM model string")
    params: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="temperature, max_tokens, ..."
    )
    use_web_search: Mapped[bool] = mapped_column(Boolean, server_default=sql("false"))
    system_prompt: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=sql("true"))

    platform: Mapped[Platform] = relationship(back_populates="agent_specs")


# --------------------------------------------------------------------------- runs & results


class Run(UUIDPk, Timestamps, Base):
    """One analysis execution for a brand across selected stages and agents."""

    __tablename__ = "runs"

    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    status: Mapped[RunStatus] = mapped_column(
        run_status_enum, server_default=RunStatus.QUEUED.value, index=True
    )
    stages: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    config: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))
    prompt_versions: Mapped[dict[str, Any]] = mapped_column(
        server_default=sql("'{}'::jsonb"), comment="prompt name -> version used"
    )
    task_id: Mapped[str | None] = mapped_column(String(255))
    triggered_by: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    total_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql("0"))

    brand: Mapped[Brand] = relationship(back_populates="runs")
    observations: Mapped[list[Observation]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True
    )
    scores: Mapped[list[Score]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True
    )
    report: Mapped[Report | None] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True
    )


class LLMCall(UUIDPk, Base):
    """Audit row for every LLM call made through `ava_core.llm_client`."""

    __tablename__ = "llm_calls"

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID | None] = _fk("runs.id", nullable=True, ondelete="SET NULL")
    stage: Mapped[FunnelStage | None] = mapped_column(funnel_stage_enum)
    purpose: Mapped[str] = mapped_column(String(64), comment="probe | judge | extract | embed ...")
    model: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str | None] = mapped_column(String(64))
    prompt_name: Mapped[str | None] = mapped_column(String(200))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    prompt_hash: Mapped[str] = mapped_column(String(64))
    messages: Mapped[list[Any] | None] = mapped_column()
    response_text: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=sql("0"))
    latency_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # ok | error
    error: Mapped[str | None] = mapped_column(Text)
    provider_request_id: Mapped[str | None] = mapped_column(String(255))


class Observation(UUIDPk, Base):
    """One measured data point: an agent's response to one probe, plus parsed signals."""

    __tablename__ = "observations"
    __table_args__ = (Index("ix_observations_run_id_stage", "run_id", "stage"),)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    run_id: Mapped[uuid.UUID] = _fk("runs.id")
    stage: Mapped[FunnelStage] = mapped_column(funnel_stage_enum)
    agent_spec_id: Mapped[uuid.UUID | None] = _fk(
        "agent_specs.id", nullable=True, ondelete="SET NULL"
    )
    intent_id: Mapped[uuid.UUID | None] = _fk("intents.id", nullable=True, ondelete="SET NULL")
    persona_id: Mapped[uuid.UUID | None] = _fk("personas.id", nullable=True, ondelete="SET NULL")
    page_id: Mapped[uuid.UUID | None] = _fk("pages.id", nullable=True, ondelete="SET NULL")
    llm_call_id: Mapped[uuid.UUID | None] = _fk("llm_calls.id", nullable=True, ondelete="SET NULL")
    prompt_name: Mapped[str | None] = mapped_column(String(200))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    response_text: Mapped[str | None] = mapped_column(Text)
    citations: Mapped[list[Any]] = mapped_column(server_default=sql("'[]'::jsonb"))
    parsed: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))
    brand_mentioned: Mapped[bool | None] = mapped_column(Boolean)
    brand_rank: Mapped[int | None] = mapped_column(Integer, comment="1-based position, if listed")
    metrics: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))
    error: Mapped[str | None] = mapped_column(Text)

    run: Mapped[Run] = relationship(back_populates="observations")


class Score(UUIDPk, Base):
    """Aggregated metric for a run. stage=NULL means the overall funnel score."""

    __tablename__ = "scores"
    __table_args__ = (Index("ix_scores_run_id_stage", "run_id", "stage"),)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    run_id: Mapped[uuid.UUID] = _fk("runs.id")
    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    stage: Mapped[FunnelStage | None] = mapped_column(funnel_stage_enum)
    platform_id: Mapped[uuid.UUID | None] = _fk("platforms.id", nullable=True, ondelete="SET NULL")
    competitor_id: Mapped[uuid.UUID | None] = _fk(
        "competitors.id", nullable=True, ondelete="CASCADE"
    )
    dimension: Mapped[str] = mapped_column(String(64), comment="e.g. stage_score, share_of_voice")
    value: Mapped[float] = mapped_column(Float, comment="0-100")
    n: Mapped[int] = mapped_column(Integer, server_default=sql("0"))
    ci_low: Mapped[float | None] = mapped_column(Float)
    ci_high: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))

    run: Mapped[Run] = relationship(back_populates="scores")


class Report(UUIDPk, Timestamps, Base):
    __tablename__ = "reports"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), unique=True
    )
    brand_id: Mapped[uuid.UUID] = _fk("brands.id")
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict[str, Any]] = mapped_column(server_default=sql("'{}'::jsonb"))

    run: Mapped[Run] = relationship(back_populates="report")
