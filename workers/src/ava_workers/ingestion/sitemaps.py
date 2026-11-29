"""Sitemap discovery and parsing (urlset, sitemapindex, gzip, plain-text)."""

from __future__ import annotations

import gzip
import zlib

from lxml import etree
from pydantic import BaseModel

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=False)


class ParsedSitemap(BaseModel):
    kind: str  # urlset | sitemapindex | text | invalid
    sitemaps: list[str] = []
    urls: list[str] = []


def decode(content: bytes) -> bytes:
    if content[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(content)
        except (OSError, EOFError, zlib.error):
            return b""
    return content


def parse_sitemap(content: bytes) -> ParsedSitemap:
    data = decode(content).strip()
    if not data:
        return ParsedSitemap(kind="invalid")
    if not data.startswith(b"<"):
        lines = [ln.strip() for ln in data.decode("utf-8", "replace").splitlines()]
        return ParsedSitemap(kind="text", urls=[ln for ln in lines if ln.startswith("http")])
    try:
        root = etree.fromstring(data, parser=_PARSER)
    except etree.XMLSyntaxError:
        return ParsedSitemap(kind="invalid")
    if root is None:
        return ParsedSitemap(kind="invalid")
    locs = [
        (el.text or "").strip()
        for el in root.iter()
        if isinstance(el.tag, str) and etree.QName(el).localname == "loc" and el.text
    ]
    tag = etree.QName(root).localname
    if tag == "sitemapindex":
        return ParsedSitemap(kind="sitemapindex", sitemaps=locs)
    return ParsedSitemap(kind="urlset", urls=locs)
