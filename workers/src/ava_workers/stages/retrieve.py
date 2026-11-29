"""RETRIEVE — do web-enabled agents find and cite the brand for relevant intents?

Asks each agent the customer's open question with web search on, then checks
whether the brand's domain appears in citations and whether the brand is named.
"""

from __future__ import annotations

from ava_core.funnel import FunnelStage
from ava_core.llm_client import LLMError
from sqlalchemy.orm import Session

from ava_workers import scoring
from ava_workers.context import RunContext
from ava_workers.mentions import cited, mentions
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

STAGE = FunnelStage.RETRIEVE


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    brand = brand_entity(ctx)
    entities = all_entities(ctx)
    # Retrieval is only meaningful for agents that can search; fall back to all if none can.
    agents = [a for a in ctx.agents if a.use_web_search] or list(ctx.agents)

    for agent in agents:
        for intent in ctx.intents_for(STAGE):
            for _ in range(ctx.samples):
                prompt = render(
                    "retrieve.discovery_query", intent=intent.text, **persona_vars(intent)
                )
                try:
                    result = probe(agent, prompt, ctx, STAGE, web_search=True)
                except LLMError as exc:
                    session.add(
                        error_observation(
                            ctx, STAGE, exc, agent=agent, intent=intent, prompt=prompt
                        )
                    )
                    continue
                urls = [c.url for c in result.citations]
                was_cited = cited(urls, brand)
                was_mentioned = mentions(result.text, brand)
                session.add(
                    observation(
                        ctx,
                        STAGE,
                        agent=agent,
                        intent=intent,
                        prompt=prompt,
                        result=result,
                        brand_mentioned=was_mentioned,
                        metrics={
                            "value": scoring.retrieve_value(was_cited, was_mentioned),
                            "cited": was_cited,
                            "entities": [
                                e.key
                                for e in entities
                                if mentions(result.text, e) or cited(urls, e)
                            ],
                            "n_citations": len(urls),
                        },
                    )
                )
