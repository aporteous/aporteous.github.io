"""Immutable snapshot of everything a stage needs, loaded once per stage task."""

from __future__ import annotations

import uuid
from typing import Any

from ava_core.db import AgentSpec, Brand, Platform, PropositionProfile, Run
from ava_core.funnel import CompetitorStatus, FunnelStage
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class AgentRef(Frozen):
    id: uuid.UUID
    name: str
    model: str
    platform_id: uuid.UUID
    platform_key: str
    params: dict[str, Any]
    use_web_search: bool
    system_prompt: str | None


class PersonaRef(Frozen):
    id: uuid.UUID
    name: str
    description: str


class IntentRef(Frozen):
    id: uuid.UUID
    text: str
    category: str
    target_stages: tuple[FunnelStage, ...]
    persona: PersonaRef | None


class CompetitorRef(Frozen):
    id: uuid.UUID
    name: str
    domain: str | None
    aliases: tuple[str, ...]


class RunContext(Frozen):
    run_id: uuid.UUID
    brand_id: uuid.UUID
    brand_name: str
    brand_domain: str
    brand_aliases: tuple[str, ...]
    config: dict[str, Any]
    agents: tuple[AgentRef, ...]
    intents: tuple[IntentRef, ...]
    competitors: tuple[CompetitorRef, ...]
    profile: dict[str, Any] | None

    @property
    def samples(self) -> int:
        return int(self.config.get("samples_per_probe", 1))

    def intents_for(self, stage: FunnelStage) -> list[IntentRef]:
        return [i for i in self.intents if not i.target_stages or stage in i.target_stages]


def load_context(session: Session, run_id: uuid.UUID) -> RunContext:
    run = session.get(Run, run_id)
    if run is None:
        raise LookupError(f"run {run_id} not found")
    brand: Brand = run.brand

    query = (
        select(AgentSpec)
        .join(Platform)
        .where(AgentSpec.is_active.is_(True), Platform.is_enabled.is_(True))
    )
    wanted = run.config.get("agent_spec_ids")
    if wanted:
        query = query.where(AgentSpec.id.in_([uuid.UUID(x) for x in wanted]))
    agents = tuple(
        AgentRef(
            id=a.id,
            name=a.name,
            model=a.model,
            platform_id=a.platform_id,
            platform_key=a.platform.key,
            params=a.params,
            use_web_search=a.use_web_search,
            system_prompt=a.system_prompt,
        )
        for a in session.scalars(query)
    )

    profile = session.scalar(
        select(PropositionProfile).where(
            PropositionProfile.brand_id == brand.id, PropositionProfile.is_current.is_(True)
        )
    )
    return RunContext(
        run_id=run.id,
        brand_id=brand.id,
        brand_name=brand.name,
        brand_domain=brand.primary_domain,
        brand_aliases=tuple(brand.aliases),
        config=run.config,
        agents=agents,
        intents=tuple(
            IntentRef(
                id=i.id,
                text=i.text,
                category=i.category,
                target_stages=tuple(FunnelStage(s) for s in i.target_stages),
                persona=PersonaRef(
                    id=i.persona.id, name=i.persona.name, description=i.persona.description
                )
                if i.persona
                else None,
            )
            for i in brand.intents
            if i.is_active
        ),
        competitors=tuple(
            CompetitorRef(id=c.id, name=c.name, domain=c.domain, aliases=tuple(c.aliases))
            for c in brand.competitors
            if c.status != CompetitorStatus.REJECTED
        ),
        profile=_profile_dict(profile) if profile else None,
    )


def _profile_dict(p: PropositionProfile) -> dict[str, Any]:
    return {
        "summary": p.summary,
        "category": p.category,
        "value_propositions": p.value_propositions,
        "target_segments": p.target_segments,
        "differentiators": p.differentiators,
        "proof_points": p.proof_points,
        "pricing": p.pricing,
        "primary_actions": p.primary_actions,
    }
