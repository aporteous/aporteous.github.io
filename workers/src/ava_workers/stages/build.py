"""BUILD — is the proposition machine-legible at source?

Crawl the brand's site with Playwright, store Pages, extract a PropositionProfile
(ground truth for later stages) and record site-level legibility signals.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ava_core import llm_client
from ava_core.db import Page, PropositionProfile
from ava_core.funnel import FunnelStage
from ava_core.llm_client import CallContext, LLMError
from ava_core.log import get_logger
from ava_core.schemas.llm_outputs import ExtractedProposition
from ava_core.settings import get_settings
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.crawler import CrawlResult, crawl_site_sync
from ava_workers.stages.common import clear_stage, error_observation, observation, render

log = get_logger(__name__)
STAGE = FunnelStage.BUILD
EXTRACT_PAGES = 8
EXTRACT_CHARS_PER_PAGE = 4_000


def site_signals(crawl: CrawlResult, profile: ExtractedProposition | None) -> dict[str, float]:
    """Inputs for scoring.build_score — each value in 0-1."""
    ok = [p for p in crawl.pages if p.error is None and (p.http_status or 0) < 400]
    n = len(ok) or 1
    allowed = crawl.site.ai_agents_allowed
    fields = (
        "summary",
        "category",
        "value_propositions",
        "target_segments",
        "differentiators",
        "primary_actions",
    )
    completeness = (
        sum(1 for f in fields if getattr(profile, f)) / len(fields) if profile is not None else 0.0
    )
    return {
        "structured_data": sum(1 for p in ok if p.signals.get("has_jsonld")) / n,
        "meta_description": sum(1 for p in ok if p.meta_description) / n,
        "single_h1": sum(1 for p in ok if len(p.signals.get("h1", [])) == 1) / n,
        "substantive_text": sum(1 for p in ok if p.word_count >= 150) / n,
        "ai_crawlers_allowed": (sum(allowed.values()) / len(allowed)) if allowed else 1.0,
        "llms_txt": 1.0 if crawl.site.llms_txt_found else 0.0,
        "proposition_completeness": completeness,
    }


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    seeds = [str(u) for u in ctx.config.get("seed_urls", [])]
    crawl = crawl_site_sync(ctx.brand_domain, seeds, get_settings().crawl_max_pages)
    log.info("build.crawled", run_id=str(ctx.run_id), pages=len(crawl.pages))

    page_ids: dict[str, str] = {}
    for p in crawl.pages:
        values = {
            "brand_id": ctx.brand_id,
            "last_run_id": ctx.run_id,
            "url": p.url,
            "canonical_url": p.canonical_url,
            "http_status": p.http_status,
            "title": p.title,
            "meta_description": p.meta_description,
            "text_content": p.text,
            "content_hash": p.content_hash,
            "word_count": p.word_count,
            "structured_data": p.structured_data,
            "signals": {**p.signals, "error": p.error},
            "crawled_at": p.crawled_at,
        }
        ins = insert(Page).values(**values)
        stmt = ins.on_conflict_do_update(
            constraint="uq_pages_brand_id_url",
            set_={k: ins.excluded[k] for k in values if k not in ("brand_id", "url")}
            | {"updated_at": func.now()},
        ).returning(Page.id)
        page_ids[p.url] = str(session.execute(stmt).scalar_one())

    usable = [p for p in crawl.pages if p.error is None and p.word_count > 0][:EXTRACT_PAGES]
    extracted: ExtractedProposition | None = None
    prompt = render(
        "build.extract_proposition",
        brand_name=ctx.brand_name,
        domain=ctx.brand_domain,
        pages=[
            {"url": p.url, "title": p.title, "text": p.text[:EXTRACT_CHARS_PER_PAGE]}
            for p in usable
        ],
    )
    try:
        extracted, result = llm_client.complete_structured(
            prompt,
            ExtractedProposition,
            model=get_settings().llm_extraction_model,
            ctx=CallContext(purpose="extract", run_id=ctx.run_id, stage=STAGE),
        )
        _save_profile(session, ctx, extracted, [page_ids[p.url] for p in usable])
    except LLMError as exc:
        log.warning("build.extract_failed", run_id=str(ctx.run_id), error=str(exc))
        session.add(error_observation(ctx, STAGE, exc, prompt=prompt))
        result = None

    signals = site_signals(crawl, extracted)
    session.add(
        observation(
            ctx,
            STAGE,
            prompt=prompt,
            result=result,
            parsed={"site": crawl.site.model_dump(), "pages_crawled": len(crawl.pages)},
            metrics={"signals": signals},
        )
    )


def _save_profile(
    session: Session, ctx: RunContext, extracted: ExtractedProposition, source_page_ids: list[str]
) -> None:
    current = session.scalar(
        select(PropositionProfile).where(
            PropositionProfile.brand_id == ctx.brand_id, PropositionProfile.is_current.is_(True)
        )
    )
    # A human-curated profile stays authoritative; store the extraction alongside it.
    make_current = current is None or current.source != "human"
    if make_current and current is not None:
        session.execute(
            update(PropositionProfile)
            .where(PropositionProfile.brand_id == ctx.brand_id)
            .values(is_current=False)
        )
        session.flush()
    next_version = (
        session.scalar(
            select(func.max(PropositionProfile.version)).where(
                PropositionProfile.brand_id == ctx.brand_id
            )
        )
        or 0
    ) + 1

    embedding: list[float] | None = None
    try:
        embedding = llm_client.embed(
            [extracted.summary], ctx=CallContext(purpose="embed", run_id=ctx.run_id, stage=STAGE)
        )[0]
    except LLMError:
        log.warning("build.embed_failed", run_id=str(ctx.run_id))

    session.add(
        PropositionProfile(
            brand_id=ctx.brand_id,
            run_id=ctx.run_id,
            version=next_version,
            is_current=make_current,
            source="extracted",
            source_page_ids=source_page_ids,
            embedding=embedding,
            **extracted.model_dump(),
        )
    )
    session.flush()
    log.info(
        "build.profile_saved",
        version=next_version,
        current=make_current,
        at=datetime.now(UTC).isoformat(),
    )
