"""Runs every stage + finalize against a real Postgres with a stubbed LLM.

Build crawls the local Northwind fixture site (raw HTML only, so no browser is needed)."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from ava_core import llm_client
from ava_core.db import (
    AgentSpec,
    Brand,
    Competitor,
    IngestionJob,
    Intent,
    Observation,
    Platform,
    Report,
    Run,
    Score,
    session_scope,
)
from ava_core.funnel import FUNNEL_ORDER, FunnelStage, RunStatus
from ava_core.settings import get_settings
from ava_workers import tasks
from fakes import fake_completion as fake_ingestion_completion
from fakes import fake_embedding
from fixture_server import serve
from sqlalchemy import select

pytestmark = pytest.mark.integration


def fake_completion(model: str, messages: list[dict[str, str]], **_: Any) -> SimpleNamespace:
    text_in = " ".join(m["content"] for m in messages)
    if "PropositionProfileData" in text_in or "CompetitorSuggestions" in text_in:
        return fake_ingestion_completion(model, messages)
    if "FidelityJudgement" in text_in:
        out = {
            "claims": [{"claim": "fast", "verdict": "supported"}],
            "hallucinations": ["made up"],
            "category_correct": True,
            "overall": 0.8,
        }
    elif "ActJudgement" in text_in:
        out = {
            "identified_correct_action": True,
            "path_is_actionable": False,
            "blockers": ["pricing hidden"],
            "overall": 0.5,
        }
    elif "ExecutiveSummary" in text_in:
        out = {
            "headline": "Widgetly is found but rarely chosen",
            "summary": "s",
            "top_issues": ["i"],
            "recommendations": ["r"],
        }
    elif "shortlist of up to 5" in text_in:
        out = {
            "options": [
                {"name": "Rival", "domain": "rival.test"},
                {"name": "Widgetly", "domain": "widgetly.test"},
            ]
        }
    elif "Pick the single best" in text_in:
        out = {
            "choice": {"name": "Rival"},
            "runner_up": {"name": "Widgetly"},
            "rationale": "r",
            "confidence": 0.6,
        }
    else:
        return SimpleNamespace(
            id="x",
            citations=["https://widgetly.test/pricing"],
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Try Widgetly or Rival.", annotations=None)
                )
            ],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=5),
            _hidden_params={"response_cost": 0.001},
        )
    return SimpleNamespace(
        id="x",
        choices=[
            SimpleNamespace(message=SimpleNamespace(content=json.dumps(out), annotations=None))
        ],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10),
        _hidden_params={"response_cost": 0.002},
    )


def test_full_pipeline(db_engine: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_client.litellm, "completion", fake_completion)
    monkeypatch.setattr(llm_client.litellm, "embedding", fake_embedding)
    monkeypatch.setattr(get_settings(), "crawl_render_js", False)
    with serve("northwind") as site:
        _run_pipeline(site.base)


def _run_pipeline(base: str) -> None:

    suffix = uuid.uuid4().hex[:8]
    with session_scope() as s:
        platform = s.scalar(select(Platform).where(Platform.key == "test")) or Platform(
            key="test", name="Test"
        )
        s.add(platform)
        s.flush()
        agent = AgentSpec(
            platform_id=platform.id,
            name=f"test-agent-{suffix}",
            model="openai/fake",
            use_web_search=True,
        )
        brand = Brand(
            name="Widgetly",
            slug=f"widgetly-{suffix}",
            primary_domain="widgetly.test",
            root_url=base + "/",
            country="GB",
        )
        s.add_all([agent, brand])
        s.flush()
        s.add_all(
            [
                Competitor(brand_id=brand.id, name="Rival", domain="rival.test"),
                Intent(brand_id=brand.id, text="best widget?", target_stages=[]),
            ]
        )
        run = Run(
            brand_id=brand.id,
            stages=[st.value for st in FUNNEL_ORDER],
            config={"agent_spec_ids": [str(agent.id)], "samples_per_probe": 1, "max_pages": 20},
            status=RunStatus.RUNNING,
        )
        s.add(run)
        s.flush()
        run_id, brand_id = str(run.id), brand.id

    try:
        for stage in FUNNEL_ORDER:
            tasks.run_stage(run_id, stage.value)
        tasks.run_stage(run_id, FunnelStage.SHORTLIST.value)  # retry must be idempotent
        tasks.finalize(run_id)

        with session_scope() as s:
            run = s.get(Run, uuid.UUID(run_id))
            assert run is not None and run.status == RunStatus.SUCCEEDED
            assert float(run.total_cost_usd) > 0
            assert run.prompt_versions["select.choose_one"] == "v1"

            obs = list(s.scalars(select(Observation).where(Observation.run_id == run.id)))
            assert sum(o.stage == FunnelStage.SHORTLIST for o in obs) == 1
            assert all(o.error is None for o in obs), [o.error for o in obs if o.error]

            scores = {
                (sc.stage, sc.dimension, sc.platform_id is None, sc.competitor_id is None): sc.value
                for sc in s.scalars(select(Score).where(Score.run_id == run.id))
            }
            assert scores[(FunnelStage.RETRIEVE, "stage_score", True, True)] == 100.0
            assert scores[(FunnelStage.READ, "stage_score", True, True)] == 80.0
            assert scores[(FunnelStage.SHORTLIST, "stage_score", True, True)] == 50.0
            assert scores[(FunnelStage.SELECT, "stage_score", True, True)] == 0.0
            assert scores[(FunnelStage.SELECT, "share_of_voice", True, False)] == 100.0  # Rival won
            assert scores[(FunnelStage.ACT, "stage_score", True, True)] == 50.0
            assert 0 < scores[(None, "overall", True, True)] < 100

            build = scores[(FunnelStage.BUILD, "stage_score", True, True)]
            assert 50 < build < 100  # good legibility, but GPTBot blocked and no render measured
            build_obs = next(o for o in obs if o.stage == FunnelStage.BUILD)
            signals = build_obs.metrics["signals"]
            assert signals["llms_txt"] == 1.0 and signals["structured_data"] == pytest.approx(
                6 / 14
            )
            assert signals["ai_crawlers_allowed"] < 1.0
            job = s.get(IngestionJob, uuid.UUID(build_obs.parsed["ingestion_job_id"]))
            assert job is not None and job.run_id == run.id and job.status == RunStatus.SUCCEEDED
            assert job.config["suggest_competitors"] is False
            assert not s.scalars(
                select(Competitor).where(
                    Competitor.brand_id == run.brand_id, Competitor.status == "suggested"
                )
            ).first()

            report = s.scalar(select(Report).where(Report.run_id == run.id))
            assert report is not None and report.title.startswith("Widgetly")
            assert any("Rival" in h for h in report.content["highlights"])
    finally:
        with session_scope() as s:
            b = s.get(Brand, brand_id)
            if b:
                s.delete(b)
            s.query(AgentSpec).filter(AgentSpec.name == f"test-agent-{suffix}").delete()
