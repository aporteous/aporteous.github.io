# One image for the Python services (api, workers, migrations).
# Targets: `api` (FastAPI) and `worker` (Celery + Playwright Chromium).
# Build context: repository root.

FROM python:3.12-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PROMPTS_DIR=/app/prompts
WORKDIR /app

# Dependencies first (cached layer), then workspace sources.
COPY pyproject.toml uv.lock ./
COPY core/pyproject.toml core/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
COPY workers/pyproject.toml workers/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-workspace --no-dev

COPY core core
COPY api api
COPY workers workers
COPY prompts prompts
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

RUN useradd --create-home --uid 10001 ava
USER ava

FROM base AS api
EXPOSE 8000
CMD ["uvicorn", "ava_api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS worker
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN playwright install --with-deps chromium && chmod -R a+rx /opt/ms-playwright
USER ava
CMD ["celery", "-A", "ava_workers.celery_app", "worker", "-Q", "default,crawl,llm", "--loglevel=INFO"]
