"""Ingestion pipeline: crawl → store pages (raw + rendered HTML) → chunk + embed →
cited PropositionProfile (proposition_extractor) → suggested competitors (competitor_finder).

`run_ingestion(job_id)` is called by the `ava.ingest_brand` task and by the Build stage.
Each step commits on its own so progress survives a crash; re-running a job is safe
(pages upsert, chunks are replaced, a new profile version is written).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

from ava_core import llm_client
from ava_core.db import (
    Brand,
    Competitor,
    IngestionJob,
    Page,
    PageChunk,
    PropositionProfile,
    session_scope,
)
from ava_core.funnel import CompetitorStatus, FunnelStage, RunStatus
from ava_core.llm_client import CallContext, LLMError
from ava_core.log import get_logger
from ava_core.prompts import get_registry
from ava_core.schemas.llm_outputs import (
    LIST_FACTS,
    PROFILE_SCHEMA_VERSION,
    SCALAR_FACTS,
    CompetitorSuggestion,
    CompetitorSuggestions,
    PropositionProfileData,
)
from ava_core.settings import get_settings
from ava_core.urls import normalise_url, site_host
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ava_workers.ingestion.chunking import chunk_sections
from ava_workers.ingestion.citations import (
    CitationReport,
    cited_urls,
    completeness,
    validate_citations,
)
from ava_workers.ingestion.crawler import CrawledPage, CrawlResult, SiteInfo, crawl
from ava_workers.ingestion.evidence import select_evidence
from ava_workers.ingestion.html import Section
from ava_workers.ingestion.urls import Market

log = get_logger(__name__)
STAGE = FunnelStage.BUILD
CrawlFn = Callable[..., Coroutine[Any, Any, CrawlResult]]


class PageSummary(BaseModel):
    url: str
    page_type: str
    http_status: int | None
    ok: bool
    word_count: int
    raw_word_count: int
    has_jsonld: bool
    has_meta_description: bool
    h1_count: int
    js_dependent: bool | None


class IngestionOutcome(BaseModel):
    job_id: uuid.UUID
    status: RunStatus
    pages: list[PageSummary] = Field(default_factory=list)
    site: SiteInfo | None = None
    profile_id: uuid.UUID | None = None
    profile_completeness: float | None = None
    competitors_suggested: int = 0
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class _JobSnapshot(BaseModel):
    job_id: uuid.UUID
    brand_id: uuid.UUID
    run_id: uuid.UUID | None
    brand_name: str
    brand_domain: str
    brand_aliases: list[str]
    root_url: str
    max_pages: int
    market: Market | None
    suggest_competitors: bool
    name_was_derived: bool


# --------------------------------------------------------------------------- entry point


def run_ingestion(job_id: uuid.UUID, *, crawl_fn: CrawlFn = crawl) -> IngestionOutcome:
    snap = _start(job_id)
    outcome = IngestionOutcome(job_id=job_id, status=RunStatus.RUNNING)
    stats: dict[str, Any] = {}
    try:
        try:
            result = asyncio.run(
                crawl_fn(snap.root_url, max_pages=snap.max_pages, market=snap.market)
            )
        except Exception as exc:
            return _finish(outcome, RunStatus.FAILED, error=f"crawl failed: {exc}"[:2000])
        outcome.site = result.site
        outcome.pages = [_summary(p) for p in result.pages]
        stats.update(result.stats())
        if not any(p.ok for p in result.pages):
            return _finish(
                outcome,
                RunStatus.FAILED,
                stats=stats,
                error=f"no pages could be fetched from {snap.root_url}",
            )

        with session_scope() as session:
            stored = _store_pages(session, snap, result.pages)
            stats["chunks"] = _store_chunks(session, snap.brand_id, stored)
        page_ids = [pid for pid, _ in stored]
        stats["chunks_embedded"] = _embed_chunks(page_ids, snap.run_id, outcome.warnings)

        page_texts = {p.url: (p.best.text if p.best else "") for _, p in stored if p.ok}
        profile = _extract_profile(snap, page_ids, stats, outcome)
        if profile is None:
            return _finish(outcome, RunStatus.FAILED, stats=stats, error=outcome.error)
        validated, report = validate_citations(profile, page_texts)
        stats["citations"] = {
            "facts_total": report.facts_total,
            "facts_kept": report.facts_kept,
            "issues": len(report.issues),
        }
        outcome.profile_completeness = completeness(validated)
        with session_scope() as session:
            outcome.profile_id = _save_profile(session, snap, validated, report, stored)

        if snap.suggest_competitors:
            outcome.competitors_suggested = _suggest_competitors(snap, validated, outcome.warnings)
        stats["competitors_suggested"] = outcome.competitors_suggested
        stats["profile_completeness"] = outcome.profile_completeness
        return _finish(outcome, RunStatus.SUCCEEDED, stats=stats)
    except Exception as exc:
        _finish(outcome, RunStatus.FAILED, stats=stats, error=f"{type(exc).__name__}: {exc}"[:2000])
        raise


# --------------------------------------------------------------------------- job lifecycle


def _start(job_id: uuid.UUID) -> _JobSnapshot:
    with session_scope() as session:
        job = session.get(IngestionJob, job_id)
        if job is None:
            raise LookupError(f"ingestion job {job_id} not found")
        brand = session.get(Brand, job.brand_id)
        assert brand is not None
        job.status = RunStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.error = None
        market = job.config.get("market")
        return _JobSnapshot(
            job_id=job.id,
            brand_id=brand.id,
            run_id=job.run_id,
            brand_name=brand.name,
            brand_domain=brand.primary_domain,
            brand_aliases=list(brand.aliases),
            root_url=job.root_url,
            max_pages=job.max_pages,
            market=Market.model_validate(market) if market else None,
            suggest_competitors=bool(job.config.get("suggest_competitors", True)),
            name_was_derived=bool(job.config.get("name_was_derived", False)),
        )


def _finish(
    outcome: IngestionOutcome,
    status: RunStatus,
    *,
    stats: dict[str, Any] | None = None,
    error: str | None = None,
) -> IngestionOutcome:
    outcome.status, outcome.error = status, error
    with session_scope() as session:
        job = session.get(IngestionJob, outcome.job_id)
        if job is not None:
            job.status = status
            job.finished_at = datetime.now(UTC)
            job.error = error
            job.stats = {**(stats or {}), "warnings": outcome.warnings}
            if outcome.site is not None:
                job.site = outcome.site.model_dump(mode="json")
    log.info("ingestion.finished", job_id=str(outcome.job_id), status=status, error=error)
    return outcome


def _summary(p: CrawledPage) -> PageSummary:
    view = p.best
    return PageSummary(
        url=p.url,
        page_type=p.page_type.value,
        http_status=p.http_status,
        ok=p.ok,
        word_count=view.word_count if view else 0,
        raw_word_count=p.raw.word_count if p.raw else 0,
        has_jsonld=bool(view and view.schema_types),
        has_meta_description=bool(view and view.meta.get("description")),
        h1_count=len(view.h1) if view else 0,
        js_dependent=p.js.js_dependent,
    )


# --------------------------------------------------------------------------- storage


def _store_pages(
    session: Session, snap: _JobSnapshot, pages: list[CrawledPage]
) -> list[tuple[uuid.UUID, CrawledPage]]:
    stored: list[tuple[uuid.UUID, CrawledPage]] = []
    for p in pages:
        view = p.best
        values: dict[str, Any] = {
            "brand_id": snap.brand_id,
            "url": p.url,
            "ingestion_job_id": snap.job_id,
            "last_run_id": snap.run_id,
            "canonical_url": view.canonical if view else None,
            "http_status": p.http_status,
            "page_type": p.page_type.value,
            "discovered_via": p.discovered_via,
            "raw_html": p.raw_html,
            "rendered_html": p.rendered_html,
            "raw_word_count": p.raw.word_count if p.raw else None,
            "js_dependent": p.js.js_dependent,
            "js_only_signals": p.js.signals,
            "title": view.title if view else None,
            "meta_description": (view.meta.get("description") if view else None),
            "meta": ({**view.meta, "lang": view.lang, "hreflang": view.hreflang} if view else {}),
            "schema_entities": view.schema_entities if view else {},
            "structured_data": view.jsonld_blocks if view else [],
            "text_content": view.text if view else None,
            "content_hash": _hash(view.text) if view else None,
            "word_count": view.word_count if view else None,
            "signals": {
                "h1": view.h1 if view else [],
                "has_jsonld": bool(view and view.schema_types),
                "schema_types": sorted(view.schema_types) if view else [],
                "prices_found": len(view.prices) if view else 0,
                "robots_meta": view.meta.get("robots") if view else None,
                "error": p.error,
            },
            "crawled_at": p.fetched_at,
        }
        ins = insert(Page).values(**values)
        stmt = ins.on_conflict_do_update(
            constraint="uq_pages_brand_id_url",
            set_={k: ins.excluded[k] for k in values if k not in ("brand_id", "url")}
            | {"updated_at": func.now()},
        ).returning(Page.id)
        stored.append((session.execute(stmt).scalar_one(), p))
    return stored


def _hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()


def _store_chunks(
    session: Session, brand_id: uuid.UUID, stored: list[tuple[uuid.UUID, CrawledPage]]
) -> int:
    settings = get_settings()
    session.execute(delete(PageChunk).where(PageChunk.page_id.in_([pid for pid, _ in stored])))
    total = 0
    for page_id, page in stored:
        view = page.best
        if not page.ok or view is None:
            continue
        sections = view.sections or ([Section(heading=None, text=view.text)] if view.text else [])
        for chunk in chunk_sections(
            sections,
            target_tokens=settings.chunk_target_tokens,
            max_tokens=settings.chunk_max_tokens,
            overlap_tokens=settings.chunk_overlap_tokens,
        ):
            session.add(
                PageChunk(
                    page_id=page_id,
                    brand_id=brand_id,
                    chunk_index=chunk.index,
                    heading=chunk.heading,
                    text=chunk.text,
                    token_estimate=chunk.token_estimate,
                )
            )
            total += 1
    return total


def _embed_chunks(page_ids: list[uuid.UUID], run_id: uuid.UUID | None, warnings: list[str]) -> int:
    """Embed chunks in batches; on provider failure keep going without vectors (warned)."""
    batch_size = get_settings().embed_batch_size
    done = 0
    with session_scope() as session:
        rows = session.execute(
            select(PageChunk, Page.title)
            .join(Page, Page.id == PageChunk.page_id)
            .where(PageChunk.page_id.in_(page_ids), PageChunk.embedding.is_(None))
            .order_by(PageChunk.page_id, PageChunk.chunk_index)
        ).all()
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            inputs = [
                "\n".join(x for x in (title, chunk.heading, chunk.text) if x)
                for chunk, title in batch
            ]
            try:
                vectors = llm_client.embed(
                    inputs, ctx=CallContext(purpose="embed", run_id=run_id, stage=STAGE)
                )
            except LLMError as exc:
                warnings.append(f"embedding failed, continuing without vectors: {exc}"[:500])
                break
            for (chunk, _), vector in zip(batch, vectors, strict=True):
                chunk.embedding = vector
            done += len(batch)
            session.flush()
    return done


# --------------------------------------------------------------------------- LLM steps


def _extract_profile(
    snap: _JobSnapshot, page_ids: list[uuid.UUID], stats: dict[str, Any], outcome: IngestionOutcome
) -> PropositionProfileData | None:
    with session_scope() as session:
        evidence = select_evidence(
            session,
            brand_id=snap.brand_id,
            page_ids=page_ids,
            budget=get_settings().evidence_char_budget,
            run_id=snap.run_id,
        )
    stats["evidence_items"] = len(evidence)
    prompt = (
        get_registry()
        .get("proposition_extractor")
        .render(
            brand_name=snap.brand_name,
            root_url=snap.root_url,
            market=snap.market.model_dump() if snap.market else None,
            evidence=[e.model_dump() for e in evidence],
        )
    )
    try:
        profile, _ = llm_client.complete_structured(
            prompt,
            PropositionProfileData,
            model=get_settings().llm_extraction_model,
            ctx=CallContext(purpose="extract", run_id=snap.run_id, stage=STAGE),
        )
    except LLMError as exc:
        outcome.error = f"proposition extraction failed: {exc}"[:2000]
        return None
    return profile


def flatten(profile: PropositionProfileData) -> dict[str, Any]:
    """Flat view stored in the legacy proposition_profiles columns (used by Read/Act)."""

    def values(field: str) -> list[str]:
        return [f.value for f in getattr(profile, field)]

    return {
        "summary": profile.summary.value if profile.summary else "",
        "category": profile.category.value[:200] if profile.category else None,
        "value_propositions": values("value_propositions"),
        "target_segments": values("target_segments"),
        "differentiators": values("differentiators"),
        "proof_points": values("proof_points"),
        "pricing": {"items": values("pricing")},
        "primary_actions": values("primary_actions"),
    }


def values_view(profile: PropositionProfileData) -> dict[str, Any]:
    """Facts without citations — compact input for downstream prompts."""
    view: dict[str, Any] = {}
    for field in SCALAR_FACTS:
        fact = getattr(profile, field)
        if fact is not None:
            view[field] = fact.value
    for field in LIST_FACTS:
        items = [f.value for f in getattr(profile, field)]
        if items:
            view[field] = items
    return view


def _save_profile(
    session: Session,
    snap: _JobSnapshot,
    profile: PropositionProfileData,
    report: CitationReport,
    stored: list[tuple[uuid.UUID, CrawledPage]],
) -> uuid.UUID:
    current = session.scalar(
        select(PropositionProfile).where(
            PropositionProfile.brand_id == snap.brand_id, PropositionProfile.is_current.is_(True)
        )
    )
    # A human-curated profile stays authoritative; the extraction is stored alongside it.
    make_current = current is None or current.source != "human"
    if make_current and current is not None:
        session.execute(
            update(PropositionProfile)
            .where(PropositionProfile.brand_id == snap.brand_id)
            .values(is_current=False)
        )
        session.flush()
    version = (
        session.scalar(
            select(func.max(PropositionProfile.version)).where(
                PropositionProfile.brand_id == snap.brand_id
            )
        )
        or 0
    ) + 1
    urls = cited_urls(profile)
    embedding: list[float] | None = None
    if profile.summary:
        try:
            embedding = llm_client.embed(
                [profile.summary.value],
                ctx=CallContext(purpose="embed", run_id=snap.run_id, stage=STAGE),
            )[0]
        except LLMError:
            log.warning("ingestion.profile_embed_failed", job_id=str(snap.job_id))
    row = PropositionProfile(
        brand_id=snap.brand_id,
        run_id=snap.run_id,
        ingestion_job_id=snap.job_id,
        version=version,
        is_current=make_current,
        source="extracted",
        data=profile.model_dump(mode="json"),
        schema_version=PROFILE_SCHEMA_VERSION,
        citation_report=report.model_dump(mode="json"),
        source_page_ids=[str(pid) for pid, p in stored if p.url in urls],
        embedding=embedding,
        **flatten(profile),
    )
    session.add(row)
    if snap.name_was_derived and profile.brand_name:
        brand = session.get(Brand, snap.brand_id)
        if brand is not None:
            brand.name = profile.brand_name.value[:200]
    session.flush()
    return row.id


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def _domain_key(domain: str | None) -> str | None:
    if not domain:
        return None
    url = domain if "://" in domain else f"https://{domain}"
    return site_host(url) or None


def filter_suggestions(
    suggestions: list[CompetitorSuggestion],
    *,
    brand_names: list[str],
    brand_domain: str,
    existing_names: set[str],
    existing_domains: set[str],
) -> list[CompetitorSuggestion]:
    """Drop the brand itself, existing competitors (incl. rejected) and duplicates (pure)."""
    own_names = {_name_key(n) for n in brand_names}
    own_domain = _domain_key(brand_domain)
    names, domains = set(existing_names), set(existing_domains)
    out: list[CompetitorSuggestion] = []
    for s in suggestions:
        name, domain = _name_key(s.name), _domain_key(s.domain)
        if not name or name in own_names or (domain and domain == own_domain):
            continue
        if name in names or (domain and domain in domains):
            continue
        names.add(name)
        if domain:
            domains.add(domain)
        out.append(s)
    return out


def _suggest_competitors(
    snap: _JobSnapshot, profile: PropositionProfileData, warnings: list[str]
) -> int:
    prompt = (
        get_registry()
        .get("competitor_finder")
        .render(
            brand_name=profile.brand_name.value if profile.brand_name else snap.brand_name,
            domain=snap.brand_domain,
            market=snap.market.model_dump() if snap.market else None,
            profile=values_view(profile),
        )
    )
    try:
        suggestions, _ = llm_client.complete_structured(
            prompt,
            CompetitorSuggestions,
            model=get_settings().llm_extraction_model,
            ctx=CallContext(purpose="extract", run_id=snap.run_id, stage=STAGE),
        )
    except LLMError as exc:
        warnings.append(f"competitor suggestions failed: {exc}"[:500])
        return 0
    if len(suggestions.competitors) < 5:
        warnings.append(
            f"competitor_finder returned only {len(suggestions.competitors)} suggestions"
        )
    with session_scope() as session:
        existing = list(
            session.scalars(select(Competitor).where(Competitor.brand_id == snap.brand_id))
        )
        keep = filter_suggestions(
            suggestions.competitors,
            brand_names=[snap.brand_name, *snap.brand_aliases]
            + ([profile.brand_name.value] if profile.brand_name else []),
            brand_domain=snap.brand_domain,
            existing_names={_name_key(c.name) for c in existing},
            existing_domains={d for c in existing if (d := _domain_key(c.domain))},
        )
        for s in keep:
            session.add(
                Competitor(
                    brand_id=snap.brand_id,
                    ingestion_job_id=snap.job_id,
                    name=s.name[:200],
                    domain=_domain_key(s.domain),
                    status=CompetitorStatus.SUGGESTED.value,
                    source="competitor_finder",
                    rationale=s.rationale,
                    confidence=s.confidence,
                    evidence=[{"overlap": s.overlap}] if s.overlap else [],
                )
            )
    return len(keep)


def create_job(
    session: Session,
    brand: Brand,
    *,
    root_url: str | None = None,
    max_pages: int | None = None,
    run_id: uuid.UUID | None = None,
    suggest_competitors: bool = True,
    name_was_derived: bool = False,
) -> IngestionJob:
    root = normalise_url(root_url or brand.root_url or f"https://{brand.primary_domain}/")
    if root is None:
        raise ValueError("brand has no valid root URL")
    market = (
        {"country": brand.country, "language": brand.language}
        if (brand.country or brand.language)
        else None
    )
    job = IngestionJob(
        brand_id=brand.id,
        run_id=run_id,
        status=RunStatus.QUEUED,
        root_url=root,
        max_pages=max_pages or get_settings().crawl_max_pages,
        config={
            "market": market,
            "suggest_competitors": suggest_competitors,
            "name_was_derived": name_was_derived,
        },
    )
    session.add(job)
    session.flush()
    return job
