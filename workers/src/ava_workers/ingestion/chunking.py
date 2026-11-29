"""Heading-aware text chunking for embeddings (pure)."""

from __future__ import annotations

from pydantic import BaseModel

from ava_workers.ingestion.html import Section

WORDS_PER_TOKEN = 0.75  # rough English average


class Chunk(BaseModel):
    index: int
    heading: str | None
    text: str
    token_estimate: int


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) / WORDS_PER_TOKEN))


def _split_words(words: list[str], max_words: int, overlap_words: int) -> list[list[str]]:
    out: list[list[str]] = []
    step = max(1, max_words - overlap_words)
    for start in range(0, len(words), step):
        out.append(words[start : start + max_words])
        if start + max_words >= len(words):
            break
    return out


def chunk_sections(
    sections: list[Section], *, target_tokens: int, max_tokens: int, overlap_tokens: int
) -> list[Chunk]:
    """Pack consecutive sections up to `target_tokens`; split oversized sections with overlap.

    A chunk never spans two different headings unless both are small, so the stored
    heading describes the chunk.
    """
    target_words = int(target_tokens * WORDS_PER_TOKEN)
    max_words = int(max_tokens * WORDS_PER_TOKEN)
    overlap_words = int(overlap_tokens * WORDS_PER_TOKEN)
    chunks: list[Chunk] = []
    pending: list[str] = []
    pending_heading: str | None = None

    def flush() -> None:
        nonlocal pending, pending_heading
        if pending:
            text = "\n".join(pending).strip()
            if text:
                chunks.append(
                    Chunk(
                        index=len(chunks),
                        heading=pending_heading,
                        text=text,
                        token_estimate=estimate_tokens(text),
                    )
                )
        pending, pending_heading = [], None

    for section in sections:
        words = section.text.split()
        if not words:
            continue
        if len(words) > max_words:
            flush()
            for part in _split_words(words, max_words, overlap_words):
                pending, pending_heading = [" ".join(part)], section.heading
                flush()
            continue
        pending_words = sum(len(p.split()) for p in pending)
        if pending and pending_words + len(words) > target_words:
            flush()
        if not pending:
            pending_heading = section.heading
        elif section.heading and section.heading != pending_heading:
            pending.append(section.heading)
        pending.append(section.text)
    flush()
    return chunks
