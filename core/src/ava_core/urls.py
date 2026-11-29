"""URL helpers shared by API and workers (pure functions)."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

_TRACKING = re.compile(r"^(utm_.*|gclid|fbclid|msclkid|mc_cid|mc_eid|_ga|srsltid|ref)$", re.I)
_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalise_url(url: str, base: str | None = None) -> str | None:
    """Canonical form used as the crawl/storage key, or None if not an http(s) URL.

    Lower-cases scheme and host, drops fragments, default ports, tracking params and
    a trailing slash (except on the root path).
    """
    url = url.strip()
    if base is not None:
        url = urljoin(base, url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if parsed.port and parsed.port != _DEFAULT_PORTS[parsed.scheme]:
        host = f"{host}:{parsed.port}"
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if not _TRACKING.match(k)
        ]
    )
    return urlunparse((parsed.scheme.lower(), host, path, "", query, ""))


def site_host(url: str) -> str:
    """Hostname without port or leading www."""
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def origin(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:100] or "brand"


def name_from_host(host: str) -> str:
    """Placeholder brand name from a host: 'shop.northwind-coffee.co.uk' -> 'Northwind Coffee'."""
    labels = [label for label in host.split(".") if label and label not in {"www", "shop", "store"}]
    generic = {"com", "co", "uk", "org", "net", "io", "de", "fr", "eu", "au", "us"}
    core = next((label for label in labels if label not in generic), labels[0] if labels else host)
    return re.sub(r"[-_]+", " ", core).title()
