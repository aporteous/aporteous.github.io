"""Pure helpers to detect brand/competitor mentions, citations and ranks in agent output."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from urllib.parse import urlparse

from pydantic import BaseModel


class Entity(BaseModel):
    """Anything we look for in agent output: the brand or a competitor."""

    key: str
    names: tuple[str, ...]
    domain: str | None = None


def normalise_domain(value: str) -> str:
    value = value.strip().lower()
    host = urlparse(value).hostname if "://" in value else value.split("/")[0]
    host = host or ""
    return host.removeprefix("www.")


def domain_matches(url_or_domain: str, domain: str) -> bool:
    host, target = normalise_domain(url_or_domain), normalise_domain(domain)
    return bool(target) and (host == target or host.endswith("." + target))


def mentions(text: str, entity: Entity) -> bool:
    lowered = text.lower()
    for name in entity.names:
        if name and re.search(rf"(?<![\w-]){re.escape(name.lower())}(?![\w-])", lowered):
            return True
    return bool(entity.domain) and normalise_domain(entity.domain or "") in lowered


def option_matches(name: str, domain: str | None, entity: Entity) -> bool:
    if domain and entity.domain and domain_matches(domain, entity.domain):
        return True
    return mentions(name, entity)


def rank_of(options: Sequence[tuple[str, str | None]], entity: Entity) -> int | None:
    """1-based rank of entity within (name, domain) options, or None if absent."""
    for i, (name, domain) in enumerate(options, start=1):
        if option_matches(name, domain, entity):
            return i
    return None


def cited(citations: Iterable[str], entity: Entity) -> bool:
    return bool(entity.domain) and any(domain_matches(c, entity.domain or "") for c in citations)
