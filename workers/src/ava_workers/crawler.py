"""Playwright crawler for the brand's own site (Build stage).

Renders pages in headless Chromium (so JS-rendered content is seen as a browser
would see it), stays on the brand's domain, and extracts the signals that make a
proposition machine-legible: JSON-LD, meta tags, headings, visible text.
It also fetches robots.txt (which AI crawlers are allowed?) and /llms.txt.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections import deque
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from ava_core.log import get_logger
from ava_core.settings import get_settings
from pydantic import BaseModel, Field

from ava_workers.mentions import domain_matches

log = get_logger(__name__)

# User agents of crawlers/fetchers used by the platforms we measure.
AI_USER_AGENTS: tuple[str, ...] = (
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-User",
    "Claude-SearchBot",
    "PerplexityBot",
    "Perplexity-User",
    "Google-Extended",
)

MAX_TEXT_CHARS = 60_000
SKIP_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".zip", ".mp4", ".webp")

_EXTRACT_JS = """
() => {
  const meta = (sel) => document.querySelector(sel)?.getAttribute('content') ?? null;
  const jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')]
    .map(s => s.textContent);
  return {
    title: document.title || null,
    meta_description: meta('meta[name="description"]'),
    robots_meta: meta('meta[name="robots"]'),
    canonical: document.querySelector('link[rel="canonical"]')?.href ?? null,
    og_title: meta('meta[property="og:title"]'),
    og_description: meta('meta[property="og:description"]'),
    h1: [...document.querySelectorAll('h1')].map(h => h.innerText.trim()).filter(Boolean),
    h2: [...document.querySelectorAll('h2')].map(h => h.innerText.trim()).filter(Boolean)
      .slice(0, 30),
    jsonld,
    text: document.body ? document.body.innerText : '',
    links: [...document.querySelectorAll('a[href]')].map(a => a.href),
  };
}
"""


class CrawledPage(BaseModel):
    url: str
    http_status: int | None
    title: str | None = None
    meta_description: str | None = None
    canonical_url: str | None = None
    text: str = ""
    content_hash: str | None = None
    word_count: int = 0
    structured_data: list[Any] = Field(default_factory=list)
    signals: dict[str, Any] = Field(default_factory=dict)
    crawled_at: datetime
    error: str | None = None


class SiteSignals(BaseModel):
    robots_txt_found: bool
    ai_agents_allowed: dict[str, bool]
    llms_txt_found: bool


class CrawlResult(BaseModel):
    pages: list[CrawledPage]
    site: SiteSignals


def _normalise(url: str) -> str:
    url, _ = urldefrag(url)
    return url.rstrip("/") or url


def _parse_jsonld(blocks: list[str]) -> list[Any]:
    parsed: list[Any] = []
    for block in blocks:
        try:
            parsed.append(json.loads(block))
        except (json.JSONDecodeError, TypeError):
            parsed.append({"_invalid": True})
    return parsed


async def _site_signals(base_url: str, user_agent: str) -> SiteSignals:
    async with httpx.AsyncClient(
        timeout=10, follow_redirects=True, headers={"User-Agent": user_agent}
    ) as client:
        robots_text = ""
        try:
            resp = await client.get(urljoin(base_url, "/robots.txt"))
            if resp.status_code == 200:
                robots_text = resp.text
        except httpx.HTTPError:
            pass
        llms = False
        try:
            resp = await client.get(urljoin(base_url, "/llms.txt"))
            llms = resp.status_code == 200 and len(resp.text.strip()) > 0
        except httpx.HTTPError:
            pass
    parser = RobotFileParser()
    parser.parse(robots_text.splitlines())
    allowed = {ua: parser.can_fetch(ua, base_url + "/") for ua in AI_USER_AGENTS}
    return SiteSignals(
        robots_txt_found=bool(robots_text), ai_agents_allowed=allowed, llms_txt_found=llms
    )


async def crawl_site(
    domain: str, seed_urls: list[str] | None = None, max_pages: int | None = None
) -> CrawlResult:
    """Breadth-first, same-domain crawl starting from the homepage and any seed URLs."""
    from playwright.async_api import async_playwright

    settings = get_settings()
    max_pages = max_pages or settings.crawl_max_pages
    base_url = f"https://{domain.removeprefix('https://').removeprefix('http://').strip('/')}"
    queue: deque[str] = deque(_normalise(u) for u in [base_url, *(seed_urls or [])])
    seen: set[str] = set(queue)
    pages: list[CrawledPage] = []

    site = await _site_signals(base_url, settings.crawl_user_agent)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context(user_agent=settings.crawl_user_agent)
        try:
            while queue and len(pages) < max_pages:
                url = queue.popleft()
                page = await context.new_page()
                now = datetime.now(UTC)
                try:
                    response = await page.goto(
                        url, timeout=settings.crawl_timeout_ms, wait_until="networkidle"
                    )
                    data: dict[str, Any] = await page.evaluate(_EXTRACT_JS)
                except Exception as exc:  # timeouts, DNS, TLS ...
                    log.warning("crawl.page_failed", url=url, error=str(exc))
                    pages.append(
                        CrawledPage(url=url, http_status=None, crawled_at=now, error=str(exc))
                    )
                    continue
                finally:
                    await page.close()

                text = (data.get("text") or "")[:MAX_TEXT_CHARS]
                structured = _parse_jsonld(data.get("jsonld") or [])
                pages.append(
                    CrawledPage(
                        url=url,
                        http_status=response.status if response else None,
                        title=data.get("title"),
                        meta_description=data.get("meta_description"),
                        canonical_url=data.get("canonical"),
                        text=text,
                        content_hash=hashlib.sha256(text.encode()).hexdigest(),
                        word_count=len(text.split()),
                        structured_data=structured,
                        signals={
                            "h1": data.get("h1", []),
                            "h2": data.get("h2", []),
                            "robots_meta": data.get("robots_meta"),
                            "og_title": data.get("og_title"),
                            "og_description": data.get("og_description"),
                            "has_jsonld": any(
                                not b.get("_invalid") for b in structured if isinstance(b, dict)
                            )
                            or any(isinstance(b, list) for b in structured),
                        },
                        crawled_at=now,
                    )
                )
                for link in data.get("links", []):
                    link = _normalise(link)
                    parsed = urlparse(link)
                    if (
                        parsed.scheme in ("http", "https")
                        and domain_matches(link, domain)
                        and not parsed.path.lower().endswith(SKIP_EXTENSIONS)
                        and link not in seen
                    ):
                        seen.add(link)
                        queue.append(link)
        finally:
            await context.close()
            await browser.close()

    return CrawlResult(pages=pages, site=site)


def crawl_site_sync(
    domain: str, seed_urls: list[str] | None = None, max_pages: int | None = None
) -> CrawlResult:
    return asyncio.run(crawl_site(domain, seed_urls, max_pages))
