import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from ava_api.deps import celery_client
from ava_api.main import app
from fastapi.testclient import TestClient


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}


def test_funnel_order(client: TestClient) -> None:
    assert client.get("/v1/funnel").json() == [
        "build",
        "retrieve",
        "read",
        "shortlist",
        "select",
        "act",
    ]


def test_openapi_lists_core_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for p in [
        "/v1/brands",
        "/v1/brands/{brand_id}/profile",
        "/v1/brands/{brand_id}/ingestions",
        "/v1/brands/{brand_id}/competitors/{competitor_id}",
        "/v1/ingestions/{job_id}",
        "/v1/brands/{brand_id}/runs",
        "/v1/runs/{run_id}/scores",
        "/v1/runs/{run_id}/report",
    ]:
        assert p in paths


class FakeCelery:
    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []

    def send_task(self, name: str, args: list[Any], queue: str) -> SimpleNamespace:
        self.sent.append((name, args))
        return SimpleNamespace(id="task-123")


@pytest.mark.integration
def test_brand_and_run_flow(client: TestClient, db_engine: Any) -> None:
    fake = FakeCelery()
    app.dependency_overrides[celery_client] = lambda: fake
    slug = f"t-{uuid.uuid4().hex[:8]}"
    try:
        r = client.post(
            "/v1/brands",
            json={
                "name": "Test",
                "slug": slug,
                "root_url": "https://test.example/",
                "ingest": False,
            },
        )
        assert r.status_code == 201, r.text
        brand_id = r.json()["brand"]["id"]
        assert r.json()["brand"]["primary_domain"] == "test.example"
        dup = {"slug": slug, "root_url": "https://x.example/", "ingest": False}
        assert client.post("/v1/brands", json=dup).status_code == 409

        r = client.post(f"/v1/brands/{brand_id}/intents", json={"text": "best widget for me?"})
        assert r.status_code == 201 and r.json()["target_stages"] == [
            "retrieve",
            "shortlist",
            "select",
        ]

        r = client.post(f"/v1/brands/{brand_id}/runs", json={"stages": ["shortlist", "select"]})
        assert r.status_code == 202, r.text
        run = r.json()
        assert run["status"] == "queued" and run["stages"] == ["shortlist", "select"]
        assert fake.sent == [("ava.run_pipeline", [run["id"]])]

        assert client.get(f"/v1/runs/{run['id']}").json()["id"] == run["id"]
        assert client.get(f"/v1/runs/{run['id']}/report").status_code == 404
        assert client.get(f"/v1/brands/{brand_id}/profile").status_code == 404
    finally:
        app.dependency_overrides.clear()
        client.delete(f"/v1/brands/{brand_id}")
