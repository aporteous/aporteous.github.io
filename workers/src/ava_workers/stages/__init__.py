"""One module per funnel stage. Each exposes `run(session, ctx) -> None`, which writes
Observations for that stage. Stages must be idempotent: `clear_stage` first."""

from collections.abc import Callable

from ava_core.funnel import FunnelStage
from sqlalchemy.orm import Session

from ava_workers.context import RunContext
from ava_workers.stages import act, build, read, retrieve, select, shortlist

StageFn = Callable[[Session, RunContext], None]

STAGES: dict[FunnelStage, StageFn] = {
    FunnelStage.BUILD: build.run,
    FunnelStage.RETRIEVE: retrieve.run,
    FunnelStage.READ: read.run,
    FunnelStage.SHORTLIST: shortlist.run,
    FunnelStage.SELECT: select.run,
    FunnelStage.ACT: act.run,
}
