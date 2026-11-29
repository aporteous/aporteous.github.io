"""Celery application. Start with: `celery -A ava_workers.celery_app worker -Q default,crawl,llm`.

Durability settings: tasks are acknowledged only after they finish (acks_late)
and re-queued if a worker dies mid-task, so every task must be idempotent.
Run state of record lives in Postgres (runs.status), not in the result backend.
"""

from __future__ import annotations

from ava_core.log import configure_logging
from ava_core.settings import get_settings
from ava_core.task_names import QUEUE_DEFAULT
from celery import Celery
from celery.signals import worker_process_init

settings = get_settings()

app = Celery("ava", broker=settings.broker_url, backend=settings.result_backend)
app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue=QUEUE_DEFAULT,
    broker_transport_options={"visibility_timeout": 4 * 3600},  # > longest task
    result_expires=7 * 24 * 3600,
    timezone="UTC",
    worker_redirect_stdouts=False,  # structlog writes to stdout itself
)
app.autodiscover_tasks(["ava_workers"], related_name="tasks", force=True)
# Stage queues (crawl vs llm) are chosen per task in tasks.run_pipeline.


@worker_process_init.connect
def _init_worker(**_: object) -> None:
    configure_logging()
