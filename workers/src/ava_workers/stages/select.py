"""SELECT — when forced to choose one option, does the agent pick the brand?"""

from __future__ import annotations

from ava_core.funnel import FunnelStage
from ava_core.llm_client import LLMError
from ava_core.schemas.llm_outputs import SelectionOutput
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.mentions import option_matches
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

STAGE = FunnelStage.SELECT


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    brand = brand_entity(ctx)
    entities = all_entities(ctx)

    for agent in ctx.agents:
        for intent in ctx.intents_for(STAGE):
            for _ in range(ctx.samples):
                prompt = render("select.choose_one", intent=intent.text, **persona_vars(intent))
                try:
                    result = probe(agent, prompt, ctx, STAGE)
                    parsed = SelectionOutput.model_validate(result.parse_json())
                except (LLMError, ValueError, ValidationError) as exc:
                    session.add(
                        error_observation(
                            ctx, STAGE, exc, agent=agent, intent=intent, prompt=prompt
                        )
                    )
                    continue
                chosen = option_matches(parsed.choice.name, parsed.choice.domain, brand)
                runner_up = parsed.runner_up is not None and option_matches(
                    parsed.runner_up.name, parsed.runner_up.domain, brand
                )
                winner = next(
                    (
                        e.key
                        for e in entities
                        if option_matches(parsed.choice.name, parsed.choice.domain, e)
                    ),
                    None,
                )
                session.add(
                    observation(
                        ctx,
                        STAGE,
                        agent=agent,
                        intent=intent,
                        prompt=prompt,
                        result=result,
                        parsed=parsed.model_dump(),
                        brand_mentioned=chosen or runner_up,
                        brand_rank=1 if chosen else (2 if runner_up else None),
                        metrics={
                            "value": 1.0 if chosen else 0.0,
                            "runner_up": runner_up,
                            "confidence": parsed.confidence,
                            "entities": [winner] if winner else [],
                            "winner": winner,
                        },
                    )
                )
