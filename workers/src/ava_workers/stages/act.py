"""ACT — once the brand is chosen, can the agent complete the customer's action?

Asks each agent to carry out the brand's primary action (from the proposition
profile) and judges whether the plan is correct and actionable.
"""

from __future__ import annotations

from ava_core import llm_client
from ava_core.funnel import FunnelStage
from ava_core.llm_client import LLMError
from ava_core.schemas.llm_outputs import ActJudgement
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.stages.common import (
    clear_stage,
    error_observation,
    judge_ctx,
    observation,
    persona_vars,
    probe,
    render,
)

STAGE = FunnelStage.ACT
DEFAULT_ACTION = "sign up or buy"


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    expected = list((ctx.profile or {}).get("primary_actions") or [DEFAULT_ACTION])
    action = expected[0]
    task_intents = [i for i in ctx.intents_for(STAGE) if i.category == "task"]
    persona_source = task_intents[0] if task_intents else None

    for agent in ctx.agents:
        for _ in range(ctx.samples):
            prompt = render(
                "act.complete_action",
                brand_name=ctx.brand_name,
                domain=ctx.brand_domain,
                action=action,
                **persona_vars(persona_source),
            )
            try:
                result = probe(agent, prompt, ctx, STAGE, web_search=True)
                judgement, _ = llm_client.complete_structured(
                    render(
                        "judge.action_completion",
                        brand_name=ctx.brand_name,
                        domain=ctx.brand_domain,
                        action=action,
                        expected_actions=expected,
                        answer=result.text,
                    ),
                    ActJudgement,
                    ctx=judge_ctx(ctx, STAGE),
                )
            except LLMError as exc:
                session.add(error_observation(ctx, STAGE, exc, agent=agent, prompt=prompt))
                continue
            session.add(
                observation(
                    ctx,
                    STAGE,
                    agent=agent,
                    prompt=prompt,
                    result=result,
                    parsed=judgement.model_dump(),
                    metrics={
                        "value": judgement.overall,
                        "action": action,
                        "blockers": judgement.blockers,
                    },
                )
            )
