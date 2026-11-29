"""ingestion: jobs, chunks, page html, cited profiles, suggested competitors

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29

Reviewed by hand: autogenerate misses CHECK constraints, the pgvector import and
that run_status already exists.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('ingestion_jobs',
    sa.Column('brand_id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('status', postgresql.ENUM(name='run_status', create_type=False), server_default='queued', nullable=False),
    sa.Column('root_url', sa.Text(), nullable=False),
    sa.Column('max_pages', sa.Integer(), server_default=sa.text('150'), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='market, suggest_competitors, ...'),
    sa.Column('site', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='robots, sitemaps, feeds, llms.txt'),
    sa.Column('stats', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='pages by type, js-dependent, chunks, warnings'),
    sa.Column('task_id', sa.String(length=255), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['brand_id'], ['brands.id'], name=op.f('fk_ingestion_jobs_brand_id_brands'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['runs.id'], name=op.f('fk_ingestion_jobs_run_id_runs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ingestion_jobs'))
    )
    op.create_index(op.f('ix_ingestion_jobs_brand_id'), 'ingestion_jobs', ['brand_id'], unique=False)
    op.create_index(op.f('ix_ingestion_jobs_run_id'), 'ingestion_jobs', ['run_id'], unique=False)
    op.create_index(op.f('ix_ingestion_jobs_status'), 'ingestion_jobs', ['status'], unique=False)
    op.create_table('page_chunks',
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('page_id', sa.UUID(), nullable=False),
    sa.Column('brand_id', sa.UUID(), nullable=False),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('heading', sa.Text(), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('token_estimate', sa.Integer(), nullable=False),
    sa.Column('embedding', Vector(1536), nullable=True),
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.ForeignKeyConstraint(['brand_id'], ['brands.id'], name=op.f('fk_page_chunks_brand_id_brands'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['pages.id'], name=op.f('fk_page_chunks_page_id_pages'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_page_chunks')),
    sa.UniqueConstraint('page_id', 'chunk_index', name='uq_page_chunks_page_id_chunk_index')
    )
    op.create_index(op.f('ix_page_chunks_brand_id'), 'page_chunks', ['brand_id'], unique=False)
    op.create_index('ix_page_chunks_embedding_hnsw', 'page_chunks', ['embedding'], unique=False, postgresql_using='hnsw', postgresql_ops={'embedding': 'vector_cosine_ops'})
    op.create_index(op.f('ix_page_chunks_page_id'), 'page_chunks', ['page_id'], unique=False)
    op.alter_column('brands', 'market', new_column_name='market_description',
                    comment="Free text, e.g. 'UK SME accounting'", existing_type=sa.String(120))
    op.drop_column('brands', 'locale')  # superseded by brands.language (nullable, explicit)
    op.add_column('brands', sa.Column('root_url', sa.Text(), nullable=True, comment='Where ingestion starts'))
    op.add_column('brands', sa.Column('country', sa.String(length=2), nullable=True, comment='ISO 3166-1 alpha-2'))
    op.add_column('brands', sa.Column('language', sa.String(length=35), nullable=True, comment='BCP 47, e.g. en-GB'))
    op.add_column('competitors', sa.Column('ingestion_job_id', sa.UUID(), nullable=True))
    op.add_column('competitors', sa.Column('status', sa.String(length=16), server_default='confirmed', nullable=False, comment='suggested (by competitor_finder, awaiting user) | confirmed | rejected'))
    op.add_column('competitors', sa.Column('source', sa.String(length=32), server_default='user', nullable=False))
    op.add_column('competitors', sa.Column('rationale', sa.Text(), nullable=True))
    op.add_column('competitors', sa.Column('confidence', sa.Float(), nullable=True))
    op.add_column('competitors', sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.create_check_constraint(
        op.f('ck_competitors_status'), 'competitors', "status IN ('suggested', 'confirmed', 'rejected')"
    )
    op.create_index(op.f('ix_competitors_ingestion_job_id'), 'competitors', ['ingestion_job_id'], unique=False)
    op.create_foreign_key(op.f('fk_competitors_ingestion_job_id_ingestion_jobs'), 'competitors', 'ingestion_jobs', ['ingestion_job_id'], ['id'], ondelete='SET NULL')
    op.add_column('pages', sa.Column('ingestion_job_id', sa.UUID(), nullable=True))
    op.add_column('pages', sa.Column('page_type', sa.String(length=32), nullable=True, comment='home | category | product | pricing | delivery | returns | ...'))
    op.add_column('pages', sa.Column('discovered_via', sa.String(length=16), nullable=True, comment='seed | link | sitemap'))
    op.add_column('pages', sa.Column('raw_html', sa.Text(), nullable=True))
    op.add_column('pages', sa.Column('rendered_html', sa.Text(), nullable=True))
    op.add_column('pages', sa.Column('raw_word_count', sa.Integer(), nullable=True))
    op.add_column('pages', sa.Column('js_dependent', sa.Boolean(), nullable=True, comment='Key content only appears after JS rendering'))
    op.add_column('pages', sa.Column('js_only_signals', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False, comment='Which key signals are JS-only'))
    op.add_column('pages', sa.Column('meta', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='meta/OG/twitter tags, hreflang, lang'))
    op.add_column('pages', sa.Column('schema_entities', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='schema.org entities of interest by @type (Product, Offer, FAQPage, ...)'))
    op.create_index(op.f('ix_pages_ingestion_job_id'), 'pages', ['ingestion_job_id'], unique=False)
    op.create_foreign_key(op.f('fk_pages_ingestion_job_id_ingestion_jobs'), 'pages', 'ingestion_jobs', ['ingestion_job_id'], ['id'], ondelete='SET NULL')
    op.add_column('proposition_profiles', sa.Column('ingestion_job_id', sa.UUID(), nullable=True))
    op.add_column('proposition_profiles', sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='Canonical cited profile (PropositionProfileData); columns above are a flat view'))
    op.add_column('proposition_profiles', sa.Column('schema_version', sa.String(length=16), nullable=True))
    op.add_column('proposition_profiles', sa.Column('citation_report', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='Dropped/unverified citations'))
    op.create_index(op.f('ix_proposition_profiles_ingestion_job_id'), 'proposition_profiles', ['ingestion_job_id'], unique=False)
    op.create_foreign_key(op.f('fk_proposition_profiles_ingestion_job_id_ingestion_jobs'), 'proposition_profiles', 'ingestion_jobs', ['ingestion_job_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_proposition_profiles_ingestion_job_id_ingestion_jobs'), 'proposition_profiles', type_='foreignkey')
    op.drop_index(op.f('ix_proposition_profiles_ingestion_job_id'), table_name='proposition_profiles')
    op.drop_column('proposition_profiles', 'citation_report')
    op.drop_column('proposition_profiles', 'schema_version')
    op.drop_column('proposition_profiles', 'data')
    op.drop_column('proposition_profiles', 'ingestion_job_id')
    op.drop_constraint(op.f('fk_pages_ingestion_job_id_ingestion_jobs'), 'pages', type_='foreignkey')
    op.drop_index(op.f('ix_pages_ingestion_job_id'), table_name='pages')
    op.drop_column('pages', 'schema_entities')
    op.drop_column('pages', 'meta')
    op.drop_column('pages', 'js_only_signals')
    op.drop_column('pages', 'js_dependent')
    op.drop_column('pages', 'raw_word_count')
    op.drop_column('pages', 'rendered_html')
    op.drop_column('pages', 'raw_html')
    op.drop_column('pages', 'discovered_via')
    op.drop_column('pages', 'page_type')
    op.drop_column('pages', 'ingestion_job_id')
    op.drop_constraint(op.f('fk_competitors_ingestion_job_id_ingestion_jobs'), 'competitors', type_='foreignkey')
    op.drop_index(op.f('ix_competitors_ingestion_job_id'), table_name='competitors')
    op.drop_constraint(op.f('ck_competitors_status'), 'competitors', type_='check')
    op.drop_column('competitors', 'evidence')
    op.drop_column('competitors', 'confidence')
    op.drop_column('competitors', 'rationale')
    op.drop_column('competitors', 'source')
    op.drop_column('competitors', 'status')
    op.drop_column('competitors', 'ingestion_job_id')
    op.drop_column('brands', 'language')
    op.drop_column('brands', 'country')
    op.drop_column('brands', 'root_url')
    op.add_column('brands', sa.Column('locale', sa.String(16), server_default='en-GB', nullable=False))
    op.alter_column('brands', 'market_description', new_column_name='market',
                    comment="e.g. 'UK SME accounting'", existing_type=sa.String(120))
    op.drop_index(op.f('ix_page_chunks_page_id'), table_name='page_chunks')
    op.drop_index('ix_page_chunks_embedding_hnsw', table_name='page_chunks', postgresql_using='hnsw', postgresql_ops={'embedding': 'vector_cosine_ops'})
    op.drop_index(op.f('ix_page_chunks_brand_id'), table_name='page_chunks')
    op.drop_table('page_chunks')
    op.drop_index(op.f('ix_ingestion_jobs_status'), table_name='ingestion_jobs')
    op.drop_index(op.f('ix_ingestion_jobs_run_id'), table_name='ingestion_jobs')
    op.drop_index(op.f('ix_ingestion_jobs_brand_id'), table_name='ingestion_jobs')
    op.drop_table('ingestion_jobs')
