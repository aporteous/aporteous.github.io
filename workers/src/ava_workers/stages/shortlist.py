"""SHORTLIST — does the brand make the agent's consideration set?"""

from __future__ import annotations

from ava_core.funnel import FunnelStage
from ava_core.llm_client import LLMError
from ava_core.schemas.llm_outputs import ShortlistOutput
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ava_workers import scoring
from ava_workers.context import RunContext
from ava_workers.mentions import rank_of
from ava_workers.stages.common import (
    all_entities,
    brand_entity,
    clear_stage,
    error_observation,
    observation,
    persona_vars,
    probe,
    render,
)

STAGE = FunnelStage.SHORTLIST


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    brand = brand_entity(ctx)
    entities = all_entities(ctx)

    for agent in ctx.agents:
        for intent in ctx.intents_for(STAGE):
            for _ in range(ctx.samples):
                prompt = render(
                    "shortlist.consideration_set", intent=intent.text, **persona_vars(intent)
                )
                try:
                    result = probe(agent, prompt, ctx, STAGE)
                    parsed = ShortlistOutput.model_validate(result.parse_json())
                except (LLMError, ValueError, ValidationError) as exc:
                    session.add(
                        error_observation(
                            ctx, STAGE, exc, agent=agent, intent=intent, prompt=prompt
                        )
                    )
                    continue
                options = [(o.name, o.domain) for o in parsed.options]
                rank = rank_of(options, brand)
                session.add(
                    observation(
                        ctx,
                        STAGE,
                        agent=agent,
                        intent=intent,
                        prompt=prompt,
                        result=result,
                        parsed=parsed.model_dump(),
                        brand_mentioned=rank is not None,
                        brand_rank=rank,
                        metrics={
                            "value": scoring.shortlist_value(rank, len(options)),
                            "list_len": len(options),
                            "entities": [
                                e.key for e in entities if rank_of(options, e) is not None
                            ],
                            "ranks": {e.key: rank_of(options, e) for e in entities},
                        },
                    )
                )
