"""Async site crawler for ingestion.

For each page we fetch the raw server HTML (httpx — what non-JS crawlers see) and the
Playwright-rendered DOM (what a browser sees), parse both, and diff them. The frontier
is a priority queue: home, pricing, delivery, returns, about, FAQ, store locator and
loyalty pages first, then categories and products (with soft quotas), then the rest.
robots.txt is honoured for every fetch (pages, sitemaps and feed probes).
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urljoin, urlparse

import httpx
from ava_core.funnel import PageType
from ava_core.log import get_logger
from ava_core.settings import get_settings
from ava_core.urls import normalise_url, origin, site_host
from pydantic import BaseModel, Field

from ava_workers.ingestion import urls as pu
from ava_workers.ingestion.html import FeedLink, ParsedHtml, parse_html
from ava_workers.ingestion.jsdiff import JsDiff, compare
from ava_workers.ingestion.robots import RobotsPolicy
from ava_workers.ingestion.sitemaps import parse_sitemap
from ava_workers.mentions import domain_matches

log = get_logger(__name__)

MAX_SITEMAP_FILES = 50
MAX_HTML_BYTES = 5_000_000
MAX_REDIRECTS = 5
FEED_PROBES: tuple[tuple[str, str], ...] = (
    ("/products.json", "product_feed"),  # Shopify
    ("/wp-json/wc/store/v1/products", "product_feed"),  # WooCommerce Store API
)


# --------------------------------------------------------------------------- models


class RenderResult(BaseModel):
    html: str
    status: int | None
    final_url: str


class Renderer(Protocol):
    async def render(self, url: str) -> RenderResult: ...


RendererFactory = Callable[[pu.Market | None], AbstractAsyncContextManager[Renderer | None]]


class CrawledPage(BaseModel):
    url: str
    http_status: int | None = None
    content_type: str | None = None
    page_type: PageType = PageType.OTHER
    discovered_via: str = "link"
    depth: int = 0
    raw_html: str | None = None
    rendered_html: str | None = None
    raw: ParsedHtml | None = None
    rendered: ParsedHtml | None = None
    js: JsDiff = Field(default_factory=JsDiff)
    error: str | None = None
    fetched_at: datetime

    @property
    def best(self) -> ParsedHtml | None:
        """Rendered view if available (superset for humans/browsers), else raw."""
        return self.rendered or self.raw

    @property
    def ok(self) -> bool:
        return self.error is None and (self.http_status or 0) < 400 and self.best is not None


class SiteInfo(BaseModel):
    root_url: str
    robots_found: bool = False
    crawl_delay: float | None = None
    ai_agents_allowed: dict[str, bool] = Field(default_factory=dict)
    llms_txt_found: bool = False
    sitemaps: list[dict[str, Any]] = Field(default_factory=list)
    sitemap_url_count: int = 0
    feeds: list[FeedLink] = Field(default_factory=list)
    skipped_by_robots: list[str] = Field(default_factory=list)
    skipped_by_robots_count: int = 0


class CrawlResult(BaseModel):
    pages: list[CrawledPage]
    site: SiteInfo

    def stats(self) -> dict[str, Any]:
        ok = [p for p in self.pages if p.ok]
        return {
            "pages_crawled": len(self.pages),
            "pages_ok": len(ok),
            "pages_by_type": dict(Counter(p.page_type.value for p in ok)),
            "js_dependent_pages": sum(1 for p in ok if p.js.js_dependent),
            "rendered_pages": sum(1 for p in ok if p.rendered is not None),
            "discovered_via": dict(Counter(p.discovered_via for p in self.pages)),
        }


# --------------------------------------------------------------------------- renderer


class PlaywrightRenderer:
    """One Chromium instance; each render uses a fresh page. Images/media/fonts are blocked."""

    def __init__(self, context: Any) -> None:
        self._context = context

    async def render(self, url: str) -> RenderResult:
        settings = get_settings()
        page = await self._context.new_page()
        try:
            response = await page.goto(url, wait_until="load", timeout=settings.crawl_timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=5_000)
            except Exception:  # long-polling sites never go idle; rendered DOM is still useful
                log.debug("crawl.networkidle_timeout", url=url)
            html = await page.content()
            return RenderResult(
                html=html, status=response.status if response else None, final_url=page.url
            )
        finally:
            await page.close()


@asynccontextmanager
async def playwright_renderer(market: pu.Market | None) -> AsyncIterator[Renderer | None]:
    settings = get_settings()
    if not settings.crawl_render_js:
        yield None
        return
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=settings.crawl_chromium_executable)
        context = await browser.new_context(
            user_agent=settings.crawl_user_agent, locale=(market.language if market else None)
        )

        async def block_heavy(route: Any) -> None:
            if route.request.resource_type in {"image", "media", "font"}:
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", block_heavy)
        try:
            yield PlaywrightRenderer(context)
        finally:
            await context.close()
            await browser.close()


# --------------------------------------------------------------------------- crawler


class _Item(BaseModel):
    url: str  # normalised: the dedupe/storage key
    fetch_url: str  # as discovered (servers may 301 between /a and /a/)
    page_type: PageType
    discovered_via: str
    depth: int
    demoted: bool = False


class Crawler:
    def __init__(
        self,
        root_url: str,
        *,
        max_pages: int,
        market: pu.Market | None,
        client: httpx.AsyncClient,
        renderer: Renderer | None,
    ) -> None:
        settings = get_settings()
        root = normalise_url(root_url)
        if root is None:
            raise ValueError(f"not an http(s) URL: {root_url}")
        self.root = root
        self.host = site_host(root)
        self.max_pages = max_pages
        self.market = market
        self.client = client
        self.renderer = renderer
        self.concurrency = max(1, settings.crawl_concurrency)
        self.policy = RobotsPolicy(None, settings.crawl_robots_token)
        self.site = SiteInfo(root_url=root)
        self._heap: list[tuple[int, int, _Item]] = []
        self._seq = itertools.count()
        self._seen: set[str] = set()
        self._type_counts: Counter[PageType] = Counter()
        self._delay = 0.0

    # -- frontier -------------------------------------------------------------

    def _push(self, url: str, via: str, depth: int, anchor: str = "") -> None:
        norm = normalise_url(url)
        if norm is None or norm in self._seen:
            return
        if not domain_matches(norm, self.host) or pu.should_skip(norm):
            return
        self._seen.add(norm)
        if not self.policy.allowed(norm):
            self.site.skipped_by_robots_count += 1
            if len(self.site.skipped_by_robots) < 50:
                self.site.skipped_by_robots.append(norm)
            return
        page_type = pu.classify(norm, anchor)
        fetch_url = urljoin(url, urlparse(url)._replace(fragment="").geturl())
        item = _Item(
            url=norm, fetch_url=fetch_url, page_type=page_type, discovered_via=via, depth=depth
        )
        prio = pu.priority(page_type, norm, self.market, depth)
        heapq.heappush(self._heap, (-prio, next(self._seq), item))

    def _pop_batch(self, n: int) -> list[_Item]:
        batch: list[_Item] = []
        while self._heap and len(batch) < n:
            neg_prio, _, item = heapq.heappop(self._heap)
            quota = pu.QUOTAS.get(item.page_type)
            if (
                quota is not None
                and not item.demoted
                and self._type_counts[item.page_type] >= quota
            ):
                item.demoted = True
                heapq.heappush(self._heap, (neg_prio + pu.QUOTA_DEMOTION, next(self._seq), item))
                continue
            self._type_counts[item.page_type] += 1  # reserve slot
            batch.append(item)
        return batch

    # -- fetching -------------------------------------------------------------

    async def _get(self, url: str) -> httpx.Response | None:
        try:
            return await self.client.get(url)
        except httpx.HTTPError as exc:
            log.debug("crawl.get_failed", url=url, error=str(exc))
            return None

    async def _site_files(self) -> None:
        base = origin(self.root)
        robots = await self._get(f"{base}/robots.txt")
        text = robots.text if robots is not None and robots.status_code == 200 else None
        self.policy = RobotsPolicy(text, self.policy.token)
        self.site.robots_found = self.policy.found
        self.site.ai_agents_allowed = self.policy.ai_agents_allowed(self.root)
        delay = self.policy.crawl_delay()
        if delay:
            self._delay = min(delay, get_settings().crawl_max_crawl_delay_s)
            self.concurrency = 1
        self.site.crawl_delay = delay

        llms = await self._get(f"{base}/llms.txt")
        self.site.llms_txt_found = bool(
            llms is not None
            and llms.status_code == 200
            and llms.text.strip()
            and "html" not in llms.headers.get("content-type", "")
        )

    async def _sitemaps(self) -> list[str]:
        base = origin(self.root)
        queue = self.policy.sitemaps or [f"{base}/sitemap.xml", f"{base}/sitemap_index.xml"]
        explicit = bool(self.policy.sitemaps)
        seen: set[str] = set()
        urls: list[str] = []
        limit = get_settings().crawl_max_sitemap_urls
        while queue and len(seen) < MAX_SITEMAP_FILES and len(urls) < limit:
            sm_url = normalise_url(queue.pop(0), base)
            if sm_url is None or sm_url in seen:
                continue
            seen.add(sm_url)
            if not self.policy.allowed(sm_url):
                continue
            resp = await self._get(sm_url)
            if resp is None or resp.status_code != 200:
                if explicit:
                    self.site.sitemaps.append(
                        {"url": sm_url, "status": getattr(resp, "status_code", None)}
                    )
                continue
            parsed = parse_sitemap(resp.content)
            if parsed.kind == "invalid":
                continue
            queue.extend(parsed.sitemaps)
            urls.extend(parsed.urls[: limit - len(urls)])
            self.site.sitemaps.append(
                {
                    "url": sm_url,
                    "status": 200,
                    "kind": parsed.kind,
                    "url_count": len(parsed.urls),
                    "child_sitemaps": len(parsed.sitemaps),
                }
            )
            for u in parsed.urls:
                if pu.FEED_URL_HINT.search(u):
                    self.site.feeds.append(FeedLink(url=u, kind="product_feed", source="sitemap"))
        self.site.sitemap_url_count = len(urls)
        return urls

    async def _probe_feeds(self) -> None:
        base = origin(self.root)
        for path, kind in FEED_PROBES:
            url = f"{base}{path}"
            if not self.policy.allowed(url):
                continue
            resp = await self._get(url)
            if resp is None or resp.status_code != 200:
                continue
            if "json" in resp.headers.get("content-type", ""):
                try:
                    resp.json()
                except ValueError:
                    continue
                self.site.feeds.append(
                    FeedLink(url=normalise_url(url) or url, kind=kind, source="probe")
                )

    async def _get_page(self, url: str) -> tuple[httpx.Response | None, str, str | None]:
        """GET following redirects manually so every hop is robots- and same-site-checked.

        Returns (response, normalised final URL, problem).
        """
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            key = normalise_url(current) or current
            try:
                resp = await self.client.get(current, follow_redirects=False)
            except httpx.HTTPError as exc:
                return None, key, f"fetch failed: {exc}"[:300]
            if not resp.is_redirect:
                return resp, key, None
            nxt = urljoin(current, resp.headers.get("location", ""))
            nxt_key = normalise_url(nxt)
            if nxt_key is None or not domain_matches(nxt_key, self.host):
                return None, key, f"redirects off-site to {nxt}"
            if not self.policy.allowed(nxt_key):
                return None, key, f"redirects to robots-disallowed {nxt_key}"
            current = nxt
        return None, normalise_url(current) or current, "too many redirects"

    async def _fetch(self, item: _Item) -> CrawledPage:
        now = datetime.now(UTC)
        page = CrawledPage(
            url=item.url,
            page_type=item.page_type,
            discovered_via=item.discovered_via,
            depth=item.depth,
            fetched_at=now,
        )
        if self._delay:
            await asyncio.sleep(self._delay)
        resp, final, problem = await self._get_page(item.fetch_url)
        page.url = final
        if resp is None:
            page.error = problem or "fetch failed"
            return page
        page.http_status = resp.status_code
        page.content_type = resp.headers.get("content-type", "")
        if resp.status_code >= 400 or "html" not in page.content_type:
            return page
        page.raw_html = resp.text[:MAX_HTML_BYTES]
        page.raw = parse_html(page.raw_html, final)
        if self.renderer is not None:
            try:
                rendered = await self.renderer.render(str(resp.url))
                page.rendered_html = rendered.html[:MAX_HTML_BYTES]
                page.rendered = parse_html(page.rendered_html, final)
            except Exception as exc:
                log.warning("crawl.render_failed", url=final, error=str(exc)[:300])
                page.error = None  # raw page is still usable
        page.js = compare(page.raw, page.rendered)
        return page

    def _refine_type(self, page: CrawledPage) -> None:
        view = page.best
        if view is None or page.page_type not in (PageType.OTHER, PageType.CATEGORY):
            return
        types = view.schema_types
        if "Product" in types and len(view.schema_entities.get("Product", [])) == 1:
            page.page_type = PageType.PRODUCT
        elif "FAQPage" in types:
            page.page_type = PageType.FAQ

    # -- main loop ------------------------------------------------------------

    async def run(self) -> CrawlResult:
        await self._site_files()
        self._push(self.root, "seed", 0)
        for url in await self._sitemaps():
            self._push(url, "sitemap", 1)
        await self._probe_feeds()

        pages: list[CrawledPage] = []
        stored: set[str] = set()
        while self._heap and len(pages) < self.max_pages:
            # Fetch the seed alone first: its links decide what is worth crawling next.
            width = 1 if not pages else min(self.concurrency, self.max_pages - len(pages))
            batch = self._pop_batch(width)
            results = await asyncio.gather(*(self._fetch(item) for item in batch))
            for item, page in zip(batch, results, strict=True):
                if page.url in stored:  # redirected onto an already-stored page
                    self._type_counts[item.page_type] -= 1
                    continue
                if page.url != item.url:
                    if not domain_matches(page.url, self.host):
                        continue
                    self._seen.add(page.url)
                stored.add(page.url)
                self._refine_type(page)
                if page.page_type != item.page_type:
                    self._type_counts[item.page_type] -= 1
                    self._type_counts[page.page_type] += 1
                pages.append(page)
                for view in (page.raw, page.rendered):
                    if view is None:
                        continue
                    self.site.feeds.extend(view.feeds)
                    for link in view.links:
                        self._push(link.url, "link", page.depth + 1, link.text)

        unique: dict[str, FeedLink] = {}
        for feed in self.site.feeds:
            unique.setdefault(feed.url, feed)
        self.site.feeds = list(unique.values())
        return CrawlResult(pages=pages, site=self.site)


async def crawl(
    root_url: str,
    *,
    max_pages: int,
    market: pu.Market | None = None,
    renderer_factory: RendererFactory = playwright_renderer,
) -> CrawlResult:
    settings = get_settings()
    headers = {"User-Agent": settings.crawl_user_agent}
    if market and market.accept_language:
        headers["Accept-Language"] = market.accept_language
    timeout = httpx.Timeout(settings.crawl_timeout_ms / 1000)
    async with (
        httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client,
        renderer_factory(market) as renderer,
    ):
        crawler = Crawler(
            root_url, max_pages=max_pages, market=market, client=client, renderer=renderer
        )
        result = await crawler.run()
    log.info("crawl.done", root=root_url, **result.stats())
    return result
