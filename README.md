# Agent Visibility Analyser

Measures how well a company's customer proposition is **found, understood and selected by AI agents** (OpenAI, Anthropic, Google Gemini, Azure OpenAI, Perplexity) across a 6-stage funnel: **Build → Retrieve → Read → Shortlist → Select → Act**.

> This repository also hosts the original GitHub Pages site (`index.html`, `css/`, `js/`, `images/`), which is untouched.

## Stack

| Layer | Tech |
|---|---|
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, pydantic v2 |
| Workers | Celery on Redis (durable: acks_late + AOF), Playwright (Chromium) |
| LLM gateway | LiteLLM, called only through `ava_core.llm_client` (every call logged with prompt, model, tokens, cost, latency) |
| Data | Postgres 16 + pgvector |
| Web | Next.js 15, TypeScript, Tailwind v4 |

## Quick start

```bash
cp .env.example .env      # add provider API keys
make dev                  # docker: postgres, redis, migrate+seed, api, worker, web
```

- Web: http://localhost:3000
- API docs: http://localhost:8000/docs

To run without Docker for the apps, run `make setup && make dev-local` (Postgres and Redis still run in Docker).

Then seed a demo brand and start a run:

```bash
make seed
curl -X POST localhost:8000/v1/brands/<brand_id>/runs -H 'content-type: application/json' -d '{}'
```

## Layout

```
api/       FastAPI + Alembic migrations
workers/   Celery tasks: crawler, funnel stages, scoring, reports
core/      shared: settings, models, schemas, prompt loader, llm_client
prompts/   versioned prompt templates (.md + YAML front-matter)
web/       Next.js frontend
infra/     docker-compose + Dockerfiles
```

`CLAUDE.md` describes the domain model and the coding conventions. `make help` lists every command.
