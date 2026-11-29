"""Shared pytest fixtures. DB-backed tests are marked `integration` and skip without Postgres."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

os.environ.setdefault("ENV", "test")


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
