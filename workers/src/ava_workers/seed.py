"""Seed reference data: platforms, default agent specs and (optionally) a demo brand.

    uv run python -m ava_workers.seed [--demo]

Idempotent. Model strings are LiteLLM identifiers; adjust to what your keys can access
(Azure uses your deployment name: azure/<deployment>).
"""

from __future__ import annotations

import argparse
from typing import Any

from ava_core.db import AgentSpec, Brand, Competitor, Intent, Persona, Platform, session_scope
from ava_core.funnel import FunnelStage, PlatformKey
from ava_core.log import configure_logging, get_logger
from sqlalchemy import select
from sqlalchemy.orm import Session

log = get_logger(__name__)

PLATFORMS: list[dict[str, Any]] = [
    {"key": PlatformKey.OPENAI, "name": "OpenAI", "supports_web_search": True},
    {"key": PlatformKey.ANTHROPIC, "name": "Anthropic", "supports_web_search": True},
    {"key": PlatformKey.GEMINI, "name": "Google Gemini", "supports_web_search": True},
    {
        "key": PlatformKey.AZURE_OPENAI,
        "name": "Azure OpenAI",
        "supports_web_search": False,
        "is_enabled": False,
    },
    {"key": PlatformKey.PERPLEXITY, "name": "Perplexity", "supports_web_search": True},
]

AGENT_SPECS: list[dict[str, Any]] = [
    {
        "platform": PlatformKey.OPENAI,
        "name": "openai-default",
        "model": "openai/gpt-4o-search-preview",
        "use_web_search": True,
    },
    {
        "platform": PlatformKey.ANTHROPIC,
        "name": "anthropic-default",
        "model": "anthropic/claude-sonnet-5-5",
        "use_web_search": True,
    },
    {
        "platform": PlatformKey.GEMINI,
        "name": "gemini-default",
        "model": "gemini/gemini-2.5-flash",
        "use_web_search": True,
    },
    {
        "platform": PlatformKey.AZURE_OPENAI,
        "name": "azure-default",
        "model": "azure/gpt-4o",
        "use_web_search": False,
    },
    {
        "platform": PlatformKey.PERPLEXITY,
        "name": "perplexity-default",
        "model": "perplexity/sonar-pro",
        "use_web_search": True,
    },
]


def seed_platforms(session: Session) -> None:
    by_key = {p.key: p for p in session.scalars(select(Platform))}
    for spec in PLATFORMS:
        if spec["key"].value not in by_key:
            platform = Platform(**{**spec, "key": spec["key"].value})
            session.add(platform)
            by_key[platform.key] = platform
    session.flush()
    existing = {a.name for a in session.scalars(select(AgentSpec))}
    for spec in AGENT_SPECS:
        if spec["name"] in existing:
            continue
        session.add(
            AgentSpec(
                platform_id=by_key[spec["platform"].value].id,
                name=spec["name"],
                model=spec["model"],
                use_web_search=spec["use_web_search"],
                params={"temperature": 0.7},
            )
        )


def seed_demo_brand(session: Session) -> None:
    if session.scalar(select(Brand).where(Brand.slug == "demo-coffee")):
        return
    brand = Brand(
        name="Example Coffee Co",
        slug="demo-coffee",
        primary_domain="example.com",
        root_url="https://example.com/",
        country="GB",
        language="en-GB",
        description="Demo brand — replace with a real one.",
        market_description="UK specialty coffee subscriptions",
        aliases=["Example Coffee"],
    )
    session.add(brand)
    session.flush()
    persona = Persona(
        brand_id=brand.id,
        name="Busy home-worker",
        description=(
            "Works from home in Manchester, drinks 3 cups a day, wants good beans "
            "delivered without effort, budget ~£20/month."
        ),
    )
    session.add(persona)
    session.flush()
    session.add_all(
        [
            Competitor(brand_id=brand.id, name="Rival Roasters", domain="rival.example"),
            Competitor(brand_id=brand.id, name="BeanBox", domain="beanbox.example"),
            Intent(
                brand_id=brand.id,
                persona_id=persona.id,
                text=(
                    "What's the best coffee bean subscription in the UK for someone "
                    "who works from home?"
                ),
                category="discovery",
                target_stages=[FunnelStage.RETRIEVE, FunnelStage.SHORTLIST, FunnelStage.SELECT],
            ),
            Intent(
                brand_id=brand.id,
                persona_id=persona.id,
                text="Sign me up for a monthly coffee subscription under £20.",
                category="task",
                target_stages=[FunnelStage.ACT, FunnelStage.SELECT],
            ),
        ]
    )


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="also create a demo brand")
    args = parser.parse_args()
    with session_scope() as session:
        seed_platforms(session)
        if args.demo:
            seed_demo_brand(session)
    log.info("seed.done", demo=args.demo)


if __name__ == "__main__":
    main()
