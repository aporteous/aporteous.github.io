"""Choose which page excerpts go into the proposition_extractor prompt.

Order: the home page, structured-data digests, then a round-robin over key page types,
then vector retrieval (pgvector) for each proposition facet to catch facts that live on
unexpected pages. Everything is packed under a character budget.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence

from ava_core import llm_client
from ava_core.db import Page, PageChunk
from ava_core.funnel import FunnelStage, PageType
from ava_core.llm_client import CallContext, LLMError
from ava_core.log import get_logger
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ava_workers.ingestion.jsonld import summarise

log = get_logger(__name__)

# Max pages per type, and chunks per page, in the type-driven pass.
TYPE_PLAN: list[tuple[PageType, int, int]] = [
    (PageType.HOME, 1, 4),
    (PageType.PRICING, 2, 3),
    (PageType.DELIVERY, 2, 2),
    (PageType.RETURNS, 2, 2),
    (PageType.LOYALTY, 2, 2),
    (PageType.ABOUT, 2, 3),
    (PageType.FAQ, 2, 3),
    (PageType.STORE_LOCATOR, 1, 2),
    (PageType.CATEGORY, 3, 1),
    (PageType.PRODUCT, 4, 1),
    (PageType.CONTACT, 1, 1),
]

FACET_QUERIES: dict[str, str] = {
    "summary": "what the company sells, who it is for and why customers choose it",
    "pricing": "prices, plans, subscription costs and discounts",
    "delivery": "delivery options, delivery times and delivery costs",
    "returns": "returns policy, refunds and exchanges",
    "loyalty": "loyalty programme, rewards, points and membership benefits",
    "locations": "store locations, opening hours and areas served",
    "proof": "customer reviews, ratings, awards and certifications",
}
RETRIEVE_PER_FACET = 3
MAX_ITEM_CHARS = 3_000


class EvidenceItem(BaseModel):
    url: str
    page_type: str
    heading: str | None = None
    text: str

    @property
    def key(self) -> str:
        return hashlib.sha1(f"{self.url}|{self.text}".encode(), usedforsecurity=False).hexdigest()


def pack(candidates: Sequence[EvidenceItem], budget: int) -> list[EvidenceItem]:
    """Keep candidates in order, de-duplicated, truncated per item, until the budget is used."""
    out: list[EvidenceItem] = []
    seen: set[str] = set()
    used = 0
    for item in candidates:
        if item.key in seen or not item.text.strip():
            continue
        text = item.text[:MAX_ITEM_CHARS]
        cost = len(text) + len(item.url) + 40
        if used + cost > budget:
            continue  # a smaller later item may still fit
        seen.add(item.key)
        out.append(item.model_copy(update={"text": text}))
        used += cost
    return out


def select_evidence(
    session: Session,
    *,
    brand_id: uuid.UUID,
    page_ids: Sequence[uuid.UUID],
    budget: int,
    run_id: uuid.UUID | None = None,
) -> list[EvidenceItem]:
    pages = list(session.scalars(select(Page).where(Page.id.in_(page_ids))))
    by_type: dict[str, list[Page]] = {}
    for page in pages:
        by_type.setdefault(page.page_type or PageType.OTHER.value, []).append(page)

    chunks_by_page: dict[uuid.UUID, list[PageChunk]] = {}
    for chunk in session.scalars(
        select(PageChunk).where(PageChunk.page_id.in_(page_ids)).order_by(PageChunk.chunk_index)
    ):
        chunks_by_page.setdefault(chunk.page_id, []).append(chunk)

    def items_for(page: Page, n_chunks: int) -> list[EvidenceItem]:
        return [
            EvidenceItem(
                url=page.url, page_type=page.page_type or "other", heading=c.heading, text=c.text
            )
            for c in chunks_by_page.get(page.id, [])[:n_chunks]
        ]

    candidates: list[EvidenceItem] = []
    for page in by_type.get(PageType.HOME.value, [])[:1]:
        candidates += items_for(page, 4)
    for page in pages:  # structured data digests (prices/ratings often only live here)
        digest = summarise(page.schema_entities or {})
        if digest:
            candidates.append(
                EvidenceItem(
                    url=page.url,
                    page_type=page.page_type or "other",
                    heading="Structured data (schema.org JSON-LD)",
                    text=digest,
                )
            )
    for page_type, max_pages, n_chunks in TYPE_PLAN[1:]:
        for page in by_type.get(page_type.value, [])[:max_pages]:
            candidates += items_for(page, n_chunks)
    candidates += _retrieve(session, brand_id, page_ids, {p.id: p for p in pages}, run_id)
    return pack(candidates, budget)


def _retrieve(
    session: Session,
    brand_id: uuid.UUID,
    page_ids: Sequence[uuid.UUID],
    pages: dict[uuid.UUID, Page],
    run_id: uuid.UUID | None,
) -> list[EvidenceItem]:
    has_vectors = session.scalar(
        select(PageChunk.id)
        .where(PageChunk.page_id.in_(page_ids), PageChunk.embedding.is_not(None))
        .limit(1)
    )
    if not has_vectors:
        return []
    try:
        vectors = llm_client.embed(
            list(FACET_QUERIES.values()),
            ctx=CallContext(purpose="embed", run_id=run_id, stage=FunnelStage.BUILD),
        )
    except LLMError as exc:
        log.warning("evidence.query_embed_failed", error=str(exc))
        return []
    out: list[EvidenceItem] = []
    for vector in vectors:
        rows = session.scalars(
            select(PageChunk)
            .where(
                PageChunk.brand_id == brand_id,
                PageChunk.page_id.in_(page_ids),
                PageChunk.embedding.is_not(None),
            )
            .order_by(PageChunk.embedding.cosine_distance(vector))
            .limit(RETRIEVE_PER_FACET)
        )
        for chunk in rows:
            page = pages[chunk.page_id]
            out.append(
                EvidenceItem(
                    url=page.url,
                    page_type=page.page_type or "other",
                    heading=chunk.heading,
                    text=chunk.text,
                )
            )
    return out
