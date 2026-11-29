"""Shared helpers for stage implementations."""

from __future__ import annotations

import uuid
from typing import Any

from ava_core import llm_client
from ava_core.db import Observation
from ava_core.funnel import FunnelStage
from ava_core.llm_client import CallContext, LLMError, LLMResult
from ava_core.prompts import RenderedPrompt, get_registry
from sqlalchemy import delete
from sqlalchemy.orm import Session

from ava_workers.context import AgentRef, CompetitorRef, IntentRef, RunContext
from ava_workers.mentions import Entity


def clear_stage(session: Session, run_id: uuid.UUID, stage: FunnelStage) -> None:
    """Delete prior observations for (run, stage) so a retried task doesn't double count."""
    session.execute(
        delete(Observation).where(Observation.run_id == run_id, Observation.stage == stage)
    )


def render(name: str, **variables: Any) -> RenderedPrompt:
    return get_registry().get(name).render(**variables)


def brand_entity(ctx: RunContext) -> Entity:
    return Entity(key="brand", names=(ctx.brand_name, *ctx.brand_aliases), domain=ctx.brand_domain)


def competitor_entity(c: CompetitorRef) -> Entity:
    return Entity(key=str(c.id), names=(c.name, *c.aliases), domain=c.domain)


def all_entities(ctx: RunContext) -> list[Entity]:
    return [brand_entity(ctx), *(competitor_entity(c) for c in ctx.competitors)]


def probe(
    agent: AgentRef,
    prompt: RenderedPrompt,
    ctx: RunContext,
    stage: FunnelStage,
    *,
    web_search: bool = False,
) -> LLMResult:
    """Send a probe prompt to the agent under test."""
    return llm_client.complete(
        prompt,
        model=agent.model,
        ctx=CallContext(purpose="probe", run_id=ctx.run_id, stage=stage),
        params=agent.params,
        system_override=agent.system_prompt,
        web_search=web_search and agent.use_web_search,
    )


def judge_ctx(ctx: RunContext, stage: FunnelStage) -> CallContext:
    return CallContext(purpose="judge", run_id=ctx.run_id, stage=stage)


def persona_vars(intent: IntentRef | None) -> dict[str, Any]:
    persona = intent.persona if intent else None
    return {"persona": persona.model_dump(mode="json") if persona else None}


def observation(
    ctx: RunContext,
    stage: FunnelStage,
    *,
    agent: AgentRef | None = None,
    intent: IntentRef | None = None,
    prompt: RenderedPrompt | None = None,
    result: LLMResult | None = None,
    **fields: Any,
) -> Observation:
    return Observation(
        run_id=ctx.run_id,
        stage=stage,
        agent_spec_id=agent.id if agent else None,
        intent_id=intent.id if intent else None,
        persona_id=intent.persona.id if intent and intent.persona else None,
        prompt_name=prompt.name if prompt else None,
        prompt_version=prompt.version_label if prompt else None,
        llm_call_id=result.llm_call_id if result else None,
        response_text=result.text if result else None,
        citations=[c.model_dump() for c in result.citations] if result else [],
        **fields,
    )


def error_observation(
    ctx: RunContext,
    stage: FunnelStage,
    exc: Exception,
    *,
    agent: AgentRef | None = None,
    intent: IntentRef | None = None,
    prompt: RenderedPrompt | None = None,
) -> Observation:
    obs = observation(
        ctx, stage, agent=agent, intent=intent, prompt=prompt, error=f"{type(exc).__name__}: {exc}"
    )
    if isinstance(exc, LLMError):
        obs.llm_call_id = exc.llm_call_id
    return obs
