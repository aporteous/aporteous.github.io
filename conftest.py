"""Shared pytest fixtures. DB-backed tests are marked `integration` and skip without Postgres."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

os.environ.setdefault("ENV", "test")
# Sandboxes with a pre-installed Chromium that doesn't match Playwright's expected revision.
if Path("/opt/pw-browsers/chromium").exists():
    os.environ.setdefault("CRAWL_CHROMIUM_EXECUTABLE", "/opt/pw-browsers/chromium")


@pytest.fixture(scope="session")
def db_engine() -> Engine:
    from ava_core.db import get_engine
    from sqlalchemy import text

    engine = get_engine()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM alembic_version"))
    except Exception as exc:
        pytest.skip(f"Postgres with migrations not available: {exc}")
    return engine


@pytest.fixture
def null_llm_sink() -> Iterator[list]:  # type: ignore[type-arg]
    """Capture llm_client audit records in memory instead of writing to the DB."""
    from ava_core import llm_client

    records: list = []  # type: ignore[type-arg]

    class Capture:
        def write(self, record: llm_client.LLMCallRecord) -> None:
            records.append(record)

    llm_client.set_sink(Capture())
    yield records
    llm_client.set_sink(llm_client.DbSink())


@pytest.fixture(scope="session")
def browser_available() -> bool:
    """Skip tests that need Playwright Chromium when it can't launch here."""
    import asyncio

    from ava_core.settings import get_settings

    async def probe() -> None:
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                executable_path=get_settings().crawl_chromium_executable
            )
            await browser.close()

    try:
        asyncio.run(probe())
    except Exception as exc:
        pytest.skip(f"Playwright Chromium unavailable: {exc}")
    return True
