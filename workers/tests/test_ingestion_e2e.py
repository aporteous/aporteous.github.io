"""End-to-end: POST /v1/brands → ingestion worker (real crawl of a fixture site, real
Postgres + pgvector, stubbed LLM) → GET /v1/brands/{id}/profile and competitors."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from ava_api.deps import celery_client
from ava_api.main import app
from ava_core import llm_client
from ava_core.db import Page, PageChunk, session_scope
from ava_core.task_names import INGEST_BRAND
from ava_workers.ingestion.pipeline import run_ingestion
from fakes import BOGUS_URL, UNFINDABLE_QUOTE, fake_completion, fake_embedding
from fastapi.testclient import TestClient
from fixture_server import FixtureSite, serve
from sqlalchemy import func, select

pytestmark = pytest.mark.integration


class FakeCelery:
    def __init__(self) -> None:
        self.sent: list[tuple[str, list[Any], str]] = []

    def send_task(self, name: str, args: list[Any], queue: str) -> SimpleNamespace:
        self.sent.append((name, args, queue))
        return SimpleNamespace(id=f"task-{len(self.sent)}")


@pytest.fixture
def api(
    db_engine: Any, browser_available: bool, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, FakeCelery]]:
    monkeypatch.setattr(llm_client.litellm, "completion", fake_completion)
    monkeypatch.setattr(llm_client.litellm, "embedding", fake_embedding)
    fake = FakeCelery()
    app.dependency_overrides[celery_client] = lambda: fake
    created: list[str] = []
    client = TestClient(app)
    client.created = created  # type: ignore[attr-defined]
    try:
        yield client, fake
    finally:
        app.dependency_overrides.clear()
        for brand_id in created:
            client.delete(f"/v1/brands/{brand_id}")


def _onboard(
    client: TestClient, fake: FakeCelery, site: FixtureSite, **extra: Any
) -> tuple[dict[str, Any], str]:
    r = client.post("/v1/brands", json={"root_url": site.base + "/", **extra})
    assert r.status_code == 201, r.text
    body = r.json()
    client.created.append(body["brand"]["id"])  # type: ignore[attr-defined]
    job_id = body["ingestion"]["id"]
    assert fake.sent[-1] == (INGEST_BRAND, [job_id], "crawl")
    outcome = run_ingestion(uuid.UUID(job_id))  # what the worker does for that task
    assert outcome.status.value == "succeeded", outcome.error
    return body, job_id


def test_northwind_onboarding_end_to_end(api: tuple[TestClient, FakeCelery]) -> None:
    client, fake = api
    with serve("northwind") as site:
        _northwind_flow(client, fake, site)


def _northwind_flow(client: TestClient, fake: FakeCelery, site: FixtureSite) -> None:
    body, job_id = _onboard(
        client, fake, site, market={"country": "gb", "language": "en-gb"}, max_pages=40
    )
    brand = body["brand"]
    assert (brand["country"], brand["language"]) == ("GB", "en-GB")
    assert body["ingestion"]["status"] == "queued" and body["ingestion"]["max_pages"] == 40
    brand_id = brand["id"]

    # Brand name was derived from the host, then replaced by the extracted brand_name.
    assert client.get(f"/v1/brands/{brand_id}").json()["name"] == "Northwind Coffee"

    job = client.get(f"/v1/ingestions/{job_id}").json()
    assert job["status"] == "succeeded"
    assert job["stats"]["pages_ok"] >= 13 and job["stats"]["js_dependent_pages"] == 0
    assert job["stats"]["chunks"] > 0 and job["stats"]["chunks_embedded"] == job["stats"]["chunks"]
    assert job["stats"]["competitors_suggested"] == 5
    assert job["site"]["ai_agents_allowed"]["GPTBot"] is False
    assert {f["kind"] for f in job["site"]["feeds"]} >= {"rss", "product_feed"}

    with session_scope() as s:
        pages = list(s.scalars(select(Page).where(Page.brand_id == uuid.UUID(brand_id))))
        assert pages and all(p.raw_html and p.rendered_html for p in pages if p.http_status == 200)
        product = next(p for p in pages if p.url.endswith("/products/house-blend"))
        assert {"Product", "Offer", "AggregateRating"} <= set(product.schema_entities)
        assert product.meta["description"]
        n_chunks = s.scalar(
            select(func.count())
            .select_from(PageChunk)
            .where(PageChunk.brand_id == uuid.UUID(brand_id), PageChunk.embedding.is_not(None))
        )
        assert n_chunks == job["stats"]["chunks"]

    profile = client.get(f"/v1/brands/{brand_id}/profile").json()
    data = profile["data"]
    crawled = {p.url for p in pages}
    facts = [data[k] for k in ("brand_name", "summary", "category") if data[k]] + [
        f
        for k in ("value_propositions", "delivery", "returns", "pricing", "primary_actions")
        for f in data[k]
    ]
    assert facts and all(f["source_urls"] and set(f["source_urls"]) <= crawled for f in facts)
    assert data["delivery"][0]["source_urls"][0].endswith("/pages/delivery")
    assert all(BOGUS_URL not in f["source_urls"] for f in facts)  # uncitable fact dropped
    issues = profile["citation_report"]["issues"]
    assert any(i["problem"] == "no_valid_source" and i["detail"] is None for i in issues)
    assert any(
        i["problem"] == "quote_not_found" and i["detail"] == UNFINDABLE_QUOTE for i in issues
    )
    assert profile["version"] == 1 and profile["is_current"] and profile["schema_version"] == "1"

    # Competitors: 5 suggested (self + duplicate filtered); user confirms, edits, rejects.
    suggested = client.get(
        f"/v1/brands/{brand_id}/competitors", params={"status": "suggested"}
    ).json()
    assert sorted(c["name"] for c in suggested) == [
        "Bean Box",
        "Grind",
        "Origin Coffee",
        "Pact Coffee",
        "Rival Roasters",
    ]
    assert all(c["source"] == "competitor_finder" and c["rationale"] for c in suggested)
    assert next(c for c in suggested if c["name"] == "Pact Coffee")["domain"] == "pact.example"
    by_name = {c["name"]: c["id"] for c in suggested}
    r = client.patch(
        f"/v1/brands/{brand_id}/competitors/{by_name['Rival Roasters']}",
        json={"status": "confirmed", "domain": "rivalroasters.example"},
    )
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert (
        client.patch(
            f"/v1/brands/{brand_id}/competitors/{by_name['Grind']}", json={"status": "rejected"}
        ).json()["status"]
        == "rejected"
    )
    assert (
        client.patch(
            f"/v1/brands/{brand_id}/competitors/{by_name['Bean Box']}", json={"status": "maybe"}
        ).status_code
        == 422
    )

    # Re-ingest: idempotent pages/chunks, new profile version, rejected not re-suggested.
    r = client.post(f"/v1/brands/{brand_id}/ingestions", json={"max_pages": 40})
    assert r.status_code == 202
    assert run_ingestion(uuid.UUID(r.json()["id"])).status.value == "succeeded"
    with session_scope() as s:
        assert s.scalar(
            select(func.count()).select_from(Page).where(Page.brand_id == uuid.UUID(brand_id))
        ) == len(pages)
        assert (
            s.scalar(
                select(func.count())
                .select_from(PageChunk)
                .where(PageChunk.brand_id == uuid.UUID(brand_id))
            )
            == n_chunks
        )
    assert client.get(f"/v1/brands/{brand_id}/profile").json()["version"] == 2
    all_comps = client.get(f"/v1/brands/{brand_id}/competitors").json()
    assert len(all_comps) == 5 and {c["status"] for c in all_comps} == {
        "suggested",
        "confirmed",
        "rejected",
    }


def test_brightside_onboarding_flags_js_and_still_profiles(
    api: tuple[TestClient, FakeCelery],
) -> None:
    client, fake = api
    with serve("brightside") as site:
        body, job_id = _onboard(
            client,
            fake,
            site,
            name="Brightside Bikes",
            market={"country": "GB", "language": "en-GB"},
        )
    brand_id = body["brand"]["id"]
    assert body["brand"]["name"] == "Brightside Bikes"
    job = client.get(f"/v1/ingestions/{job_id}").json()
    assert job["stats"]["js_dependent_pages"] >= 5
    with session_scope() as s:
        pages = {
            p.url.split("/", 3)[-1]: p
            for p in s.scalars(select(Page).where(Page.brand_id == uuid.UUID(brand_id)))
        }
        home = pages["en-gb"]
        assert (
            home.js_dependent
            and "h1" in home.js_only_signals
            and "jsonld:Product" in home.js_only_signals
        )
        assert (
            "City E1" not in (home.raw_html or "").split("<script")[0]
        )  # raw shell has no content
        assert "Brightside Bikes — electric bikes" in (home.rendered_html or "")
        assert pages["en-gb/delivery"].js_dependent is False
    profile = client.get(f"/v1/brands/{brand_id}/profile").json()["data"]
    assert profile["delivery"][0]["source_urls"][0].endswith("/en-gb/delivery")
    assert (
        client.get(f"/v1/brands/{brand_id}").json()["name"] == "Brightside Bikes"
    )  # user-set name kept


def test_profile_404_before_ingestion(api: tuple[TestClient, FakeCelery]) -> None:
    client, fake = api
    r = client.post("/v1/brands", json={"root_url": "https://example.invalid/", "ingest": False})
    assert r.status_code == 201 and r.json()["ingestion"] is None and fake.sent == []
    client.created.append(r.json()["brand"]["id"])  # type: ignore[attr-defined]
    assert client.get(f"/v1/brands/{r.json()['brand']['id']}/profile").status_code == 404
    assert client.post("/v1/brands", json={"root_url": "ftp://x.test/"}).status_code == 422
    assert (
        client.post(
            "/v1/brands", json={"root_url": "https://x.test/", "market": {"country": "GBR"}}
        ).status_code
        == 422
    )


def test_unreachable_site_fails_job_cleanly(api: tuple[TestClient, FakeCelery]) -> None:
    client, _fake = api
    r = client.post("/v1/brands", json={"root_url": "http://127.0.0.1:9/", "max_pages": 3})
    client.created.append(r.json()["brand"]["id"])  # type: ignore[attr-defined]
    outcome = run_ingestion(uuid.UUID(r.json()["ingestion"]["id"]))
    assert outcome.status.value == "failed" and "no pages could be fetched" in (outcome.error or "")
    job = client.get(f"/v1/ingestions/{r.json()['ingestion']['id']}").json()
    assert job["status"] == "failed" and job["error"]
