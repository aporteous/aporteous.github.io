"""Compare raw server HTML with the rendered DOM to flag JS-only key content.

Most AI crawlers (GPTBot, ClaudeBot, PerplexityBot, ...) do not execute JavaScript, so
content that only exists after rendering is effectively invisible to them.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ava_workers.ingestion.html import ParsedHtml

MIN_RENDERED_WORDS = 100
TEXT_RATIO = 0.5


class JsDiff(BaseModel):
    js_dependent: bool | None = None  # None = not measured (no render)
    signals: list[str] = Field(default_factory=list)
    raw_words: int = 0
    rendered_words: int = 0


def compare(raw: ParsedHtml | None, rendered: ParsedHtml | None) -> JsDiff:
    if rendered is None or raw is None:
        return JsDiff(
            raw_words=raw.word_count if raw else 0,
            rendered_words=rendered.word_count if rendered else 0,
        )
    signals: list[str] = []
    if (
        rendered.word_count >= MIN_RENDERED_WORDS
        and raw.word_count < TEXT_RATIO * rendered.word_count
    ):
        signals.append("main_text")
    if rendered.h1 and not raw.h1:
        signals.append("h1")
    if rendered.title and not raw.title:
        signals.append("title")
    if rendered.prices and not raw.prices:
        signals.append("price")
    signals.extend(f"jsonld:{t}" for t in sorted(rendered.schema_types - raw.schema_types))
    if len(rendered.links) >= 10 and len(raw.links) < TEXT_RATIO * len(rendered.links):
        signals.append("navigation_links")
    return JsDiff(
        js_dependent=bool(signals),
        signals=signals,
        raw_words=raw.word_count,
        rendered_words=rendered.word_count,
    )
