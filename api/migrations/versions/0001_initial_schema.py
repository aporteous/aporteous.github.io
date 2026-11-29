"""Initial schema: core entities, llm_calls audit log, pgvector.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql as pg

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIM = 1536
FUNNEL_STAGES = ("build", "retrieve", "read", "shortlist", "select", "act")
RUN_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")

funnel_stage = pg.ENUM(*FUNNEL_STAGES, name="funnel_stage", create_type=False)
run_status = pg.ENUM(*RUN_STATUSES, name="run_status", create_type=False)


def _pk() -> sa.Column:
    return sa.Column(
        "id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _jsonb(name: str, default: str = "'[]'::jsonb", **kw: object) -> sa.Column:
    return sa.Column(name, pg.JSONB(), server_default=sa.text(default), nullable=False, **kw)


def _fk(name: str, target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> sa.Column:
    return sa.Column(
        name, pg.UUID(as_uuid=True), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def _index_fks(table: str, *cols: str) -> None:
    for col in cols:
        op.create_index(f"ix_{table}_{col}", table, [col])


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    funnel_stage.create(op.get_bind(), checkfirst=True)
    run_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "brands",
        _pk(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("primary_domain", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("market", sa.String(120), comment="e.g. 'UK SME accounting'"),
        sa.Column("locale", sa.String(16), server_default="en-GB", nullable=False),
        _jsonb("aliases"),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_brands_slug"),
    )

    op.create_table(
        "platforms",
        _pk(),
        sa.Column("key", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("supports_web_search", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("key", name="uq_platforms_key"),
    )

    op.create_table(
        "agent_specs",
        _pk(),
        _fk("platform_id", "platforms.id", ondelete="RESTRICT"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("model", sa.String(200), nullable=False, comment="LiteLLM model string"),
        _jsonb("params", "'{}'::jsonb", comment="temperature, max_tokens, ..."),
        sa.Column("use_web_search", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("system_prompt", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("name", "version", name="uq_agent_specs_name_version"),
    )
    _index_fks("agent_specs", "platform_id")

    op.create_table(
        "competitors",
        _pk(),
        _fk("brand_id", "brands.id"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("domain", sa.String(255)),
        _jsonb("aliases"),
        sa.Column("notes", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint("brand_id", "name", name="uq_competitors_brand_id_name"),
    )
    _index_fks("competitors", "brand_id")

    op.create_table(
        "personas",
        _pk(),
        _fk("brand_id", "brands.id"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        _jsonb("attributes", "'{}'::jsonb"),
        *_timestamps(),
        sa.UniqueConstraint("brand_id", "name", name="uq_personas_brand_id_name"),
    )
    _index_fks("personas", "brand_id")

    op.create_table(
        "intents",
        _pk(),
        _fk("brand_id", "brands.id"),
        _fk("persona_id", "personas.id", nullable=True, ondelete="SET NULL"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "category",
            sa.String(32),
            server_default="discovery",
            nullable=False,
            comment="discovery | comparison | branded | task",
        ),
        _jsonb("target_stages", comment="FunnelStage values this intent probes"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_timestamps(),
    )
    _index_fks("intents", "brand_id", "persona_id")

    op.create_table(
        "runs",
        _pk(),
        _fk("brand_id", "brands.id"),
        sa.Column("status", run_status, server_default="queued", nullable=False),
        _jsonb("stages"),
        _jsonb("config", "'{}'::jsonb"),
        _jsonb("prompt_versions", "'{}'::jsonb", comment="prompt name -> version used"),
        sa.Column("task_id", sa.String(255)),
        sa.Column("triggered_by", sa.String(255)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.Column("total_cost_usd", sa.Numeric(12, 6), server_default=sa.text("0"), nullable=False),
        *_timestamps(),
    )
    _index_fks("runs", "brand_id", "status")

    op.create_table(
        "pages",
        _pk(),
        _fk("brand_id", "brands.id"),
        _fk("last_run_id", "runs.id", nullable=True, ondelete="SET NULL"),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text()),
        sa.Column("http_status", sa.Integer()),
        sa.Column("title", sa.Text()),
        sa.Column("meta_description", sa.Text()),
        sa.Column("text_content", sa.Text()),
        sa.Column("content_hash", sa.String(64)),
        sa.Column("word_count", sa.Integer()),
        _jsonb("structured_data", comment="Parsed JSON-LD blocks"),
        _jsonb(
            "signals",
            "'{}'::jsonb",
            comment="Machine-legibility signals (robots meta, headings, OG tags, ...)",
        ),
        sa.Column("embedding", Vector(EMBEDDING_DIM)),
        sa.Column("crawled_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("brand_id", "url", name="uq_pages_brand_id_url"),
    )
    _index_fks("pages", "brand_id", "last_run_id")
    op.create_index(
        "ix_pages_embedding_hnsw",
        "pages",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "proposition_profiles",
        _pk(),
        _fk("brand_id", "brands.id"),
        _fk("run_id", "runs.id", nullable=True, ondelete="SET NULL"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("source", sa.String(32), server_default="extracted", nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("category", sa.String(200)),
        _jsonb("value_propositions"),
        _jsonb("target_segments"),
        _jsonb("differentiators"),
        _jsonb("proof_points"),
        _jsonb("pricing", "'{}'::jsonb"),
        _jsonb("primary_actions", comment="e.g. buy, book demo, get quote"),
        _jsonb("source_page_ids"),
        sa.Column("embedding", Vector(EMBEDDING_DIM)),
        *_timestamps(),
        sa.UniqueConstraint("brand_id", "version", name="uq_proposition_profiles_brand_id_version"),
    )
    _index_fks("proposition_profiles", "brand_id", "run_id")
    op.create_index(
        "uq_proposition_profiles_one_current",
        "proposition_profiles",
        ["brand_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )

    op.create_table(
        "llm_calls",
        _pk(),
        _created_at(),
        _fk("run_id", "runs.id", nullable=True, ondelete="SET NULL"),
        sa.Column("stage", funnel_stage),
        sa.Column("purpose", sa.String(64), nullable=False, comment="probe | judge | extract | embed ..."),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("provider", sa.String(64)),
        sa.Column("prompt_name", sa.String(200)),
        sa.Column("prompt_version", sa.String(32)),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("messages", pg.JSONB()),
        sa.Column("response_text", sa.Text()),
        sa.Column("input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("provider_request_id", sa.String(255)),
    )
    _index_fks("llm_calls", "created_at", "run_id")

    op.create_table(
        "observations",
        _pk(),
        _created_at(),
        _fk("run_id", "runs.id"),
        sa.Column("stage", funnel_stage, nullable=False),
        _fk("agent_spec_id", "agent_specs.id", nullable=True, ondelete="SET NULL"),
        _fk("intent_id", "intents.id", nullable=True, ondelete="SET NULL"),
        _fk("persona_id", "personas.id", nullable=True, ondelete="SET NULL"),
        _fk("page_id", "pages.id", nullable=True, ondelete="SET NULL"),
        _fk("llm_call_id", "llm_calls.id", nullable=True, ondelete="SET NULL"),
        sa.Column("prompt_name", sa.String(200)),
        sa.Column("prompt_version", sa.String(32)),
        sa.Column("response_text", sa.Text()),
        _jsonb("citations"),
        _jsonb("parsed", "'{}'::jsonb"),
        sa.Column("brand_mentioned", sa.Boolean()),
        sa.Column("brand_rank", sa.Integer(), comment="1-based position, if listed"),
        _jsonb("metrics", "'{}'::jsonb"),
        sa.Column("error", sa.Text()),
    )
    _index_fks(
        "observations", "run_id", "agent_spec_id", "intent_id", "persona_id", "page_id", "llm_call_id"
    )
    op.create_index("ix_observations_run_id_stage", "observations", ["run_id", "stage"])

    op.create_table(
        "scores",
        _pk(),
        _created_at(),
        _fk("run_id", "runs.id"),
        _fk("brand_id", "brands.id"),
        sa.Column("stage", funnel_stage),
        _fk("platform_id", "platforms.id", nullable=True, ondelete="SET NULL"),
        _fk("competitor_id", "competitors.id", nullable=True, ondelete="CASCADE"),
        sa.Column("dimension", sa.String(64), nullable=False, comment="e.g. stage_score, share_of_voice"),
        sa.Column("value", sa.Float(), nullable=False, comment="0-100"),
        sa.Column("n", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("ci_low", sa.Float()),
        sa.Column("ci_high", sa.Float()),
        _jsonb("details", "'{}'::jsonb"),
    )
    _index_fks("scores", "run_id", "brand_id", "platform_id", "competitor_id")
    op.create_index("ix_scores_run_id_stage", "scores", ["run_id", "stage"])

    op.create_table(
        "reports",
        _pk(),
        _fk("run_id", "runs.id"),
        _fk("brand_id", "brands.id"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("summary", sa.Text()),
        _jsonb("content", "'{}'::jsonb"),
        *_timestamps(),
        sa.UniqueConstraint("run_id", name="uq_reports_run_id"),
    )
    _index_fks("reports", "brand_id")


def downgrade() -> None:
    for table in (
        "reports",
        "scores",
        "observations",
        "llm_calls",
        "proposition_profiles",
        "pages",
        "runs",
        "intents",
        "personas",
        "competitors",
        "agent_specs",
        "platforms",
        "brands",
    ):
        op.drop_table(table)
    run_status.drop(op.get_bind(), checkfirst=True)
    funnel_stage.drop(op.get_bind(), checkfirst=True)
