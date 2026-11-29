"""READ — do agents understand the brand's proposition correctly?

Asks each agent to describe the brand, then an LLM judge compares the answer
with the current PropositionProfile claim by claim.
"""

from __future__ import annotations

from ava_core import llm_client
from ava_core.funnel import FunnelStage
from ava_core.llm_client import LLMError
from ava_core.log import get_logger
from ava_core.schemas.llm_outputs import FidelityJudgement
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.stages.common import (
    clear_stage,
    error_observation,
    judge_ctx,
    observation,
    probe,
    render,
)

log = get_logger(__name__)
STAGE = FunnelStage.READ


def run(session: Session, ctx: RunContext) -> None:
    clear_stage(session, ctx.run_id, STAGE)
    if ctx.profile is None:
        log.warning("read.skipped_no_profile", run_id=str(ctx.run_id))
        return

    for agent in ctx.agents:
        for _ in range(ctx.samples):
            prompt = render(
                "read.describe_brand", brand_name=ctx.brand_name, domain=ctx.brand_domain
            )
            try:
                result = probe(agent, prompt, ctx, STAGE)
                judgement, _ = llm_client.complete_structured(
                    render(
                        "judge.proposition_fidelity",
                        brand_name=ctx.brand_name,
                        profile=ctx.profile,
                        answer=result.text,
                    ),
                    FidelityJudgement,
                    ctx=judge_ctx(ctx, STAGE),
                )
            except LLMError as exc:
                session.add(error_observation(ctx, STAGE, exc, agent=agent, prompt=prompt))
                continue
            verdicts = [c.verdict for c in judgement.claims]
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
                        "supported": verdicts.count("supported"),
                        "missing": verdicts.count("missing"),
                        "contradicted": verdicts.count("contradicted"),
                        "hallucinations": len(judgement.hallucinations),
                        "category_correct": judgement.category_correct,
                    },
                )
            )
