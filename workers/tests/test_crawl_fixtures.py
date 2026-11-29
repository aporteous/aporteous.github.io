"""Crawl the two locally saved fixture sites with the real crawler (httpx + Playwright)."""

from __future__ import annotations

import asyncio

import pytest
from ava_core.funnel import PageType
from ava_workers.ingestion.crawler import CrawlResult, crawl
from ava_workers.ingestion.urls import Market
from fixture_server import FixtureSite, serve

GB = Market(country="GB", language="en-GB")


def _crawl(site: FixtureSite, max_pages: int = 150, market: Market | None = GB) -> CrawlResult:
    return asyncio.run(crawl(site.base + "/", max_pages=max_pages, market=market))


def _path(site: FixtureSite, url: str) -> str:
    return url.removeprefix(site.base) or "/"


@pytest.fixture(scope="module")
def northwind(browser_available: bool):  # type: ignore[no-untyped-def]
    with serve("northwind") as site:
        yield site, _crawl(site)


@pytest.fixture(scope="module")
def brightside(browser_available: bool):  # type: ignore[no-untyped-def]
    with serve("brightside") as site:
        yield site, _crawl(site)


def test_northwind_covers_priority_page_types(northwind) -> None:  # type: ignore[no-untyped-def]
    _site, result = northwind
    types = {p.page_type for p in result.pages if p.ok}
    assert {
        PageType.HOME,
        PageType.CATEGORY,
        PageType.PRODUCT,
        PageType.PRICING,
        PageType.DELIVERY,
        PageType.RETURNS,
        PageType.ABOUT,
        PageType.FAQ,
        PageType.STORE_LOCATOR,
        PageType.LOYALTY,
    } <= types
    assert all(p.raw_html and p.rendered_html for p in result.pages if p.ok)
    assert not any(p.js.js_dependent for p in result.pages if p.ok)


def test_northwind_respects_robots_and_skips_transactional(northwind) -> None:  # type: ignore[no-untyped-def]
    site, result = northwind
    requested = set(site.requests)
    assert "/private/staff.html" not in requested  # linked AND in sitemap, but disallowed
    assert not any(r.startswith(("/account", "/cart")) for r in requested)
    assert f"{site.base}/private/staff.html" in result.site.skipped_by_robots
    assert result.site.ai_agents_allowed["GPTBot"] is False
    assert result.site.ai_agents_allowed["ClaudeBot"] is True


def test_northwind_structured_data_meta_sitemaps_feeds(northwind) -> None:  # type: ignore[no-untyped-def]
    site, result = northwind
    by_path = {_path(site, p.url): p for p in result.pages}
    assert by_path["/"].best.schema_types == {"Organization"}  # from @graph
    assert {"Product", "Offer", "AggregateRating"} <= by_path[
        "/products/house-blend"
    ].best.schema_types
    assert "FAQPage" in by_path["/pages/faq"].best.schema_types
    assert "LocalBusiness" in by_path["/stores"].best.schema_types
    assert by_path["/pricing"].best.meta["description"].startswith("Coffee subscriptions")
    assert by_path["/"].best.meta["og:title"].startswith("Northwind Coffee")
    assert by_path["/pages/wholesale"].discovered_via == "sitemap"  # not linked anywhere
    assert result.site.sitemaps[0]["url"] == f"{site.base}/sitemap.xml"
    assert result.site.llms_txt_found
    feeds = {(_path(site, f.url), f.kind) for f in result.site.feeds}
    assert ("/blog/feed.xml", "rss") in feeds and ("/products.json", "product_feed") in feeds


def test_northwind_prioritises_key_pages_under_budget(browser_available: bool) -> None:
    with serve("northwind") as site:
        result = _crawl(site, max_pages=6)
    paths = [_path(site, p.url) for p in result.pages]
    assert paths[0] == "/"
    assert {p.page_type for p in result.pages} <= {
        PageType.HOME,
        PageType.PRICING,
        PageType.DELIVERY,
        PageType.RETURNS,
        PageType.ABOUT,
        PageType.FAQ,
        PageType.STORE_LOCATOR,
        PageType.LOYALTY,
    }
    assert "/blog/brewing-guide" not in paths and "/pages/wholesale" not in paths


def test_brightside_flags_js_only_content(brightside) -> None:  # type: ignore[no-untyped-def]
    site, result = brightside
    by_path = {_path(site, p.url): p for p in result.pages}
    home = by_path["/en-gb"]
    assert home.js.js_dependent is True
    assert {"main_text", "h1", "price", "jsonld:Product"} <= set(home.js.signals)
    assert home.raw and not home.raw.h1 and home.rendered and home.rendered.h1
    assert by_path["/en-gb/delivery"].js.js_dependent is False  # server-rendered page
    assert by_path["/en-gb/bikes/city-e1"].page_type == PageType.PRODUCT  # refined via JSON-LD
    # Product pages are only linked from the JS-rendered nav: found via rendered DOM.
    assert by_path["/en-gb/bikes/city-e1"].discovered_via == "link"


def test_brightside_gzipped_sitemap_index(brightside) -> None:  # type: ignore[no-untyped-def]
    _site, result = brightside
    kinds = [s.get("kind") for s in result.site.sitemaps]
    assert kinds == ["sitemapindex", "urlset"]
    assert result.site.sitemaps[1]["url"].endswith(".xml.gz")
    assert not result.site.llms_txt_found


def test_brightside_market_prioritisation(browser_available: bool) -> None:
    with serve("brightside") as site:
        gb = [_path(site, p.url) for p in _crawl(site, max_pages=6).pages]
        fr = [
            _path(site, p.url)
            for p in _crawl(site, max_pages=4, market=Market(country="FR", language="fr-FR")).pages
        ]
    assert not any(p.startswith("/fr-fr") for p in gb)
    assert {"/en-gb/delivery", "/en-gb/pricing", "/en-gb/returns"} <= set(gb)
    assert any(p.startswith("/fr-fr") for p in fr)
