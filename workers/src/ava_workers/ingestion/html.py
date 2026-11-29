"""HTML parsing: links, meta tags, JSON-LD, feeds, visible text and heading sections."""

from __future__ import annotations

import json
import re
from typing import Any

from ava_core.urls import normalise_url
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag
from pydantic import BaseModel, Field

from ava_workers.ingestion.jsonld import extract_entities

_DROP = ["script", "style", "noscript", "template", "svg", "iframe", "canvas"]
_BOILERPLATE = ["nav", "header", "footer", "aside", "form"]
_HEADING_MARK = "⁣H⁣"
_WS = re.compile(r"\s+")
_NUM = r"\d[\d,]*(?:\.\d+)?"
PRICE = re.compile(
    rf"(?:[£$€¥]\s?{_NUM}|\b(?:GBP|USD|EUR|AUD|CAD|CHF|SEK|NOK|DKK|JPY)\s?{_NUM}"
    rf"|{_NUM}\s?(?:€|£|kr|zł|EUR|GBP|USD)\b)"
)
FEED_TYPES = {
    "application/rss+xml": "rss",
    "application/atom+xml": "atom",
    "application/feed+json": "json_feed",
}
FEED_URL = re.compile(
    r"(/products\.json$|/feeds?(/|\.xml$|$)|google[-_]?shopping|merchant[-_]?(center|feed)"
    r"|product[-_]?feed|\.rss$|\.atom$|/wc/store(/v\d)?/products)",
    re.I,
)


class Link(BaseModel):
    url: str
    text: str = ""


class FeedLink(BaseModel):
    url: str
    kind: str  # rss | atom | json_feed | product_feed
    source: str  # link_tag | anchor | probe | sitemap


class Section(BaseModel):
    heading: str | None
    text: str


class ParsedHtml(BaseModel):
    title: str | None = None
    lang: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    canonical: str | None = None
    hreflang: list[dict[str, str]] = Field(default_factory=list)
    h1: list[str] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    feeds: list[FeedLink] = Field(default_factory=list)
    jsonld_blocks: list[Any] = Field(default_factory=list)
    schema_entities: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    text: str = ""
    sections: list[Section] = Field(default_factory=list)
    word_count: int = 0
    prices: list[str] = Field(default_factory=list)

    @property
    def schema_types(self) -> set[str]:
        return {k for k, v in self.schema_entities.items() if v}


def _clean(text: str) -> str:
    return _WS.sub(" ", text).strip()


def _parse_jsonld(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    for tag in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = tag.string or tag.get_text()
        try:
            blocks.append(json.loads(raw))
        except (json.JSONDecodeError, TypeError) as exc:
            blocks.append({"_invalid": True, "error": str(exc)[:200]})
    return blocks


def _meta(soup: BeautifulSoup) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("name") or tag.get("property") or tag.get("http-equiv")
        content = tag.get("content")
        if isinstance(key, str) and isinstance(content, str):
            meta[key.lower()[:100]] = content[:1000]
    return meta


def _sections(root: Tag) -> list[Section]:
    for tag in root.find_all(["h1", "h2", "h3"]):
        tag.replace_with(NavigableString(f"\n{_HEADING_MARK}{_clean(tag.get_text(' '))}\n"))
    sections: list[Section] = []
    heading: str | None = None
    buf: list[str] = []
    for line in root.get_text("\n").split("\n"):
        line = _clean(line)
        if not line:
            continue
        if line.startswith(_HEADING_MARK):
            if buf:
                sections.append(Section(heading=heading, text="\n".join(buf)))
            heading, buf = line.removeprefix(_HEADING_MARK) or None, []
        else:
            buf.append(line)
    if buf:
        sections.append(Section(heading=heading, text="\n".join(buf)))
    return sections


def parse_html(html: str, base_url: str) -> ParsedHtml:
    soup = BeautifulSoup(html, "lxml")
    out = ParsedHtml()
    if soup.title and soup.title.string:
        out.title = _clean(soup.title.string)
    if soup.html and isinstance(soup.html.get("lang"), str):
        out.lang = str(soup.html.get("lang"))
    out.meta = _meta(soup)
    out.jsonld_blocks = _parse_jsonld(soup)
    out.schema_entities = extract_entities(out.jsonld_blocks)

    for link in soup.find_all("link", href=True):
        rel = [r.lower() for r in (link.get("rel") or [])]
        href = normalise_url(str(link["href"]), base_url)
        if not href:
            continue
        if "canonical" in rel:
            out.canonical = href
        if "alternate" in rel and link.get("hreflang"):
            out.hreflang.append({"lang": str(link["hreflang"]), "href": href})
        feed_type = str(link.get("type") or "").lower()
        if "alternate" in rel and feed_type in FEED_TYPES:
            out.feeds.append(FeedLink(url=href, kind=FEED_TYPES[feed_type], source="link_tag"))

    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = normalise_url(str(anchor["href"]), base_url)
        if not href:
            continue
        text = _clean(anchor.get_text(" "))[:200]
        if FEED_URL.search(href):
            out.feeds.append(FeedLink(url=href, kind="product_feed", source="anchor"))
        if href not in seen:
            seen.add(href)
            out.links.append(Link(url=href, text=text))

    for tag in soup(_DROP):
        tag.decompose()
    out.h1 = [h for h in (_clean(h.get_text(" ")) for h in soup.find_all("h1")) if h]
    body = soup.body or soup
    out.text = _clean(body.get_text(" "))
    out.word_count = len(out.text.split())
    out.prices = PRICE.findall(out.text)[:50]

    main = soup.find("main") or soup.select_one('[role="main"]')
    root = main if isinstance(main, Tag) else body
    if root is body:
        for tag in root.find_all(_BOILERPLATE):
            tag.decompose()
    out.sections = _sections(root) if isinstance(root, Tag) else []
    return out
