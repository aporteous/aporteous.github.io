"""Celery task names shared by API (producer) and workers (consumer).

The API enqueues by name so it never imports worker code (or Playwright).
"""

RUN_PIPELINE = "ava.run_pipeline"
INGEST_BRAND = "ava.ingest_brand"
QUEUE_DEFAULT = "default"
QUEUE_CRAWL = "crawl"
QUEUE_LLM = "llm"
