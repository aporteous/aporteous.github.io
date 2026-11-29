"""Page-type classification and crawl prioritisation (pure functions)."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

from ava_core.funnel import PageType
from ava_core.schemas.entities import Market

__all__ = ["Market", "classify", "priority", "should_skip"]

# Checked in order; first match wins. Matched against "/path + ' ' + anchor text", lower-cased.
_PATTERNS: list[tuple[PageType, re.Pattern[str]]] = [
    (
        PageType.STORE_LOCATOR,
        re.compile(
            r"store[-_ ]?locator|find[-_ ]?a[-_ ]?(store|shop)|/stores?\b|/shops\b|/locations?\b"
            r"|/branches\b|/filialen|/magasins|/boutiques|our[-_ ]stores"
        ),
    ),
    (
        PageType.LOYALTY,
        re.compile(
            r"loyalty|rewards?\b|membership|/members?\b|/points\b|/club\b|/vip\b|treueprogramm|fidelit"
        ),
    ),
    (
        PageType.PRICING,
        re.compile(r"pricing|/prices?\b|/plans?\b|/tarifs?|/preise|subscriptions?\b|/finance\b"),
    ),
    (
        PageType.DELIVERY,
        re.compile(r"deliver|shipping|/livraison|/versand|/lieferung|/envio|/spedizion"),
    ),
    (
        PageType.RETURNS,
        re.compile(r"returns?\b|refunds?|exchanges?\b|/retours?|/r(ue|ü)ckgabe|/devoluci"),
    ),
    (PageType.FAQ, re.compile(r"/faqs?\b|\bfaqs?\b|/help\b|/support\b|questions|/hilfe|/aide")),
    (
        PageType.ABOUT,
        re.compile(
            r"about|our[-_ ]story|who[-_ ]we[-_ ]are|/company\b|/ueber[-_]uns|/uber[-_]uns"
            r"|/a[-_]propos|/qui[-_]sommes"
        ),
    ),
    (PageType.CONTACT, re.compile(r"/contact|/kontakt")),
    (PageType.PRODUCT, re.compile(r"/products?/[^/]+|/p/[^/]+|/item/|/dp/|-p-\d+|/sku/")),
    (
        PageType.CATEGORY,
        re.compile(
            r"/collections?/|/categor(y|ies)/|/c/[^/]+|/shop\b|/department|/range/|/bikes?\b|/catalog"
        ),
    ),
    (PageType.BLOG, re.compile(r"/blog|/news|/articles?|/press|/magazine|/journal")),
    (
        PageType.LEGAL,
        re.compile(r"/terms|/privacy|/cookie|/legal|/imprint|/impressum|/accessibility"),
    ),
]

# Never crawl: transactional/account pages and internal search.
_SKIP = re.compile(
    r"/(cart|basket|checkout|login|log-in|signin|sign-in|logout|register|signup|account|my-account"
    r"|wishlist|search)(/|$|\?)|[?&](q|query|search|sort|filter|page)=|\.(pdf|jpe?g|png|gif|svg|webp"
    r"|zip|mp4|mp3|css|js|ico|xml|json)$",
    re.I,
)

BASE_PRIORITY: dict[PageType, int] = {
    PageType.HOME: 100,
    PageType.PRICING: 90,
    PageType.DELIVERY: 88,
    PageType.RETURNS: 88,
    PageType.ABOUT: 85,
    PageType.FAQ: 84,
    PageType.STORE_LOCATOR: 82,
    PageType.LOYALTY: 82,
    PageType.CATEGORY: 75,
    PageType.PRODUCT: 70,
    PageType.CONTACT: 55,
    PageType.OTHER: 35,
    PageType.LEGAL: 25,
    PageType.BLOG: 15,
}

# Soft quotas: beyond these, a type's pages are demoted so 150 pages aren't all products.
QUOTAS: dict[PageType, int] = {
    PageType.HOME: 1,
    PageType.PRODUCT: 40,
    PageType.CATEGORY: 25,
    PageType.BLOG: 5,
    PageType.LEGAL: 5,
    PageType.OTHER: 30,
}
QUOTA_DEMOTION = 60

_LOCALE_SEGMENT = re.compile(r"^[a-z]{2}(?:[-_][a-z]{2})?$")


def should_skip(url: str) -> bool:
    parsed = urlparse(url)
    return bool(_SKIP.search(parsed.path + ("?" + parsed.query if parsed.query else "")))


def classify(url: str, anchor_text: str = "") -> PageType:
    parsed = urlparse(url)
    path = unquote(parsed.path).lower().rstrip("/")
    segments = [s for s in path.split("/") if s]
    if not segments or (len(segments) == 1 and _LOCALE_SEGMENT.match(segments[0])):
        return PageType.HOME
    haystack = f"{path}/ {anchor_text.lower()}"
    for page_type, pattern in _PATTERNS:
        if pattern.search(haystack):
            return page_type
    return PageType.OTHER


def locale_affinity(url: str, market: Market | None) -> int:
    """Boost URLs in the target market's locale folder; demote other locales' folders."""
    if market is None or not (market.language or market.country):
        return 0
    segments = [s for s in urlparse(url).path.lower().split("/") if s]
    if not segments or not _LOCALE_SEGMENT.match(segments[0]):
        return 0
    seg = segments[0].replace("_", "-")
    lang = (market.language or "").lower()
    primary = lang.split("-")[0]
    country = (market.country or "").lower()
    wanted = {lang, primary, country, f"{primary}-{country}"} - {"", "-"}
    if seg in wanted or (seg.split("-")[0] == primary and (not country or seg.endswith(country))):
        return 15
    return -40


def priority(page_type: PageType, url: str, market: Market | None, depth: int) -> int:
    return BASE_PRIORITY[page_type] + locale_affinity(url, market) - 2 * depth


# Sitemap entries that look like product feeds rather than pages.
FEED_URL_HINT = re.compile(r"(product[-_]?feed|google[-_]?shopping|merchant|/feeds?/)", re.I)
