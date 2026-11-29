# CLAUDE.md — Agent Visibility Analyser

A SaaS tool that measures how well a company's customer proposition is **found, understood and selected by AI agents** (ChatGPT/OpenAI, Claude/Anthropic, Gemini, Azure OpenAI, Perplexity), and whether those agents can then **act** on it.

Read this file before changing code. It covers the domain model, how the code is laid out, and the rules every change must follow.

---

## 1. The 6-stage agent funnel

Every measurement belongs to one stage. The stages are ordered: each one depends on the stages before it. The canonical enum is `ava_core.funnel.FunnelStage`.

| # | Stage | Question | How we measure it | Worker module |
|---|---|---|---|---|
| 1 | **Build** | Is the proposition *machine-legible at source*? | Crawl the brand's site with Playwright. Score JSON-LD, meta descriptions, a single H1, substantive text, whether robots.txt lets AI crawlers in (GPTBot, ClaudeBot, PerplexityBot, …), and `/llms.txt`. Extract the **PropositionProfile**, which is the ground truth for later stages. | `stages/build.py`, `crawler.py` |
| 2 | **Retrieve** | Do agents *find and cite* the brand for relevant intents? | Ask web-enabled agents open customer questions. Check whether the brand's domain is in the citations (weight 0.6) and whether the brand is named (weight 0.4). | `stages/retrieve.py` |
| 3 | **Read** | Do agents *understand* the proposition correctly? | Ask each agent to describe the brand. An LLM judge compares the answer with the PropositionProfile claim by claim (supported / missing / contradicted) and lists hallucinations. | `stages/read.py` |
| 4 | **Shortlist** | Does the brand make the agent's *consideration set*? | Ask for a ranked top 5 for each intent. Rank 1 scores 1.0, falling to 0.5 for last place, and 0 if the brand isn't listed. Also records share of voice against competitors. | `stages/shortlist.py` |
| 5 | **Select** | Does the agent *pick* the brand? | Force a single choice for each intent. The score is the selection rate, plus who won instead. | `stages/select.py` |
| 6 | **Act** | Can the agent *complete the customer's action* with the brand? | Ask the agent to carry out the brand's primary action (from the profile, e.g. "start a free trial"). A judge checks whether the plan is correct and actionable, and lists blockers. | `stages/act.py` |

**Scoring** (`workers/src/ava_workers/scoring.py`, pure functions):
- Stage scores run from 0 to 100. Proportions get a Wilson 95% CI. Means of judge scores get a normal-approximation CI.
- Overall = weighted mean of the stages that were measured. Weights: Build 0.10, Retrieve 0.20, Read 0.20, Shortlist 0.20, Select 0.20, Act 0.10. Weights are renormalised when stages are skipped.
- `funnel_conversion` = the product of the stage scores, a rough end-to-end rate.
- If you change a formula, bump `SCORING_VERSION`. It is stored on every `Score.details`.

## 2. Core entities

The ORM lives in `core/src/ava_core/db/models.py`. API DTOs live in `core/src/ava_core/schemas/entities.py`, and structured LLM outputs in `core/src/ava_core/schemas/llm_outputs.py`.

| Entity | What it is | Key relations |
|---|---|---|
| **Brand** | The company/proposition being measured (`primary_domain`, `aliases`, `market`) | has many Pages, Competitors, Personas, Intents, PropositionProfiles, Runs |
| **Page** | A crawled page on the brand's own site: text, JSON-LD, legibility `signals`, a pgvector `embedding` | Brand; `last_run_id` |
| **PropositionProfile** | Versioned ground truth for the proposition: summary, value props, segments, differentiators, proof points, pricing, primary actions. Only **one `is_current`** per brand. `source` is `extracted` or `human`, and a human profile is never overwritten by an extraction. | Brand, Run |
| **Competitor** | A named alternative (`domain`, `aliases`) used for share of voice | Brand |
| **Persona** | A simulated customer on whose behalf an agent acts | Brand |
| **Intent** | A customer need or task posed to agents. `category` is discovery / comparison / branded / task. `target_stages` limits which stages use it (empty = all). | Brand, optional Persona |
| **Platform** | A provider surface: `openai`, `anthropic`, `gemini`, `azure_openai`, `perplexity` | has many AgentSpecs |
| **AgentSpec** | A concrete agent under test: platform + LiteLLM `model` string + `params` + `use_web_search` + optional system prompt. Versioned by `(name, version)`. | Platform |
| **Run** | One analysis of a brand across the selected stages and agents. Holds `status`, `config`, `prompt_versions` used, and `total_cost_usd`. | Brand; has many Observations and Scores; one Report |
| **Observation** | One data point: one agent's response to one probe (prompt name/version, response, citations, `parsed` output, `brand_mentioned`, `brand_rank`, `metrics.value` from 0 to 1, `error`) | Run, AgentSpec, Intent, Persona, Page, LLMCall |
| **Score** | An aggregated metric for a run. `stage = NULL` means overall. `dimension` is `stage_score`, `share_of_voice` or `overall`. Can be per platform or per competitor. | Run, Brand, Platform, Competitor |
| **Report** | Output for a run: score table, highlights and an LLM executive summary | Run (1:1), Brand |
| *LLMCall* | Supporting audit table. One row per LLM call, written by `llm_client`. | Run |

Observation contract: every non-Build stage writes `metrics["value"]` (a float from 0 to 1). `aggregate.py` scores from that value alone. If a stage takes part in share of voice, it also writes `metrics["entities"]`, a list of `"brand"` and/or competitor UUID strings. Probe failures are stored with `error` set and are excluded from scores. If *every* probe in a run fails, the run is marked `failed`.

## 3. Repository layout

```
api/        FastAPI app (ava_api) + Alembic migrations (api/migrations, api/alembic.ini)
workers/    Celery app (ava_workers): crawler, stages/, scoring, aggregate, report, seed
core/       Shared package (ava_core): settings, funnel enums, db models, schemas, prompts loader, llm_client
prompts/    Versioned .md prompt templates with YAML front-matter (see prompts/README.md)
web/        Next.js 15 + TypeScript + Tailwind v4 (App Router, server components call the API)
infra/      docker-compose.yml, Dockerfiles, postgres init
```

Python is a **uv workspace** (root `pyproject.toml`, members `core`, `api`, `workers`). There is one lockfile, `uv.lock`.

**Run flow:** `POST /v1/brands/{id}/runs` inserts a `Run` with status `queued`, commits, then enqueues the `ava.run_pipeline` task **by name**. The API never imports worker code. The pipeline marks the run `running` and builds a Celery chain: `run_stage(build)` on the `crawl` queue → `run_stage(...)` on the `llm` queue → … → `finalize` (scores + report + cost). `mark_failed` is the errback.

**Job queue choice:** Celery on Redis (AOF on) with `acks_late`, `task_reject_on_worker_lost` and `prefetch=1`. Postgres `runs.status` is the source of truth, not the result backend. **Every task must be idempotent**: stages start with `clear_stage()`, and `finalize` deletes and recreates scores and the report. If we outgrow this (long human-in-the-loop flows, multi-day schedules), Temporal is the planned replacement. Keep task bodies thin so they can move.

## 4. Coding conventions

### General
- **Typed everything.** Python passes `mypy --strict`, with no untyped defs and no bare `Any` where a model would do. TypeScript has `strict` and `noUncheckedIndexedAccess`.
- **Pydantic models at every boundary**: API request/response (`schemas/entities.py`), LLM structured outputs (`schemas/llm_outputs.py`), settings (`pydantic-settings`), prompt front-matter (`PromptMeta`), and stage context snapshots (`RunContext`, frozen). Don't pass raw dicts between modules.
- SQLAlchemy 2.0 typed ORM (`Mapped[...]`), sync sessions (psycopg 3) in both the API and workers. Use `session_scope()` in workers and the `DbSession` dependency in the API.
- Python 3.12 syntax (`X | None`, PEP 695 generics). Ruff is the linter and formatter (line length 100).
- Small pure functions for logic (scoring, mention matching), kept apart from I/O, so they are easy to unit test.

### LLM calls — one gateway, always logged
- **All LLM calls go through `ava_core.llm_client`**: `complete()`, `complete_structured()` or `embed()`. No other module may import `litellm`, `openai`, `anthropic` or any provider SDK. A test enforces this (`test_litellm_only_imported_in_llm_client`).
- Every call is logged with **prompt** (name, version, sha256, and the full messages unless `LLM_LOG_PROMPT_TEXT=false`), **model**, provider, **input/output tokens**, **cost (USD)**, **latency (ms)**, status/error, run_id, stage and purpose. Logs go to structlog (`llm_call` event) and to the `llm_calls` table. The DB sink writes in its own transaction, so audit rows survive rollbacks.
- Pass a `CallContext(purpose=..., run_id=..., stage=...)` on every call. Purposes are `probe` (an agent under test), `judge`, `extract`, `summarise` and `embed`.
- Probe the agents under test with `AgentSpec.model`. Internal work uses `LLM_JUDGE_MODEL`, `LLM_EXTRACTION_MODEL` and `LLM_EMBEDDING_MODEL`.
- Model strings are LiteLLM identifiers: `openai/…`, `anthropic/…`, `gemini/…`, `azure/<deployment>`, `perplexity/…`.

### Prompts
- Prompts live only in `/prompts` as `<group>/<name>.v<N>.md` with YAML front-matter. **No prompt strings in Python.** Load them with `get_registry().get(name).render(**vars)`.
- **Never edit a version that has been used in a run.** Copy it to `v<N+1>`. Runs record `(name, version)` on every Observation and LLMCall.
- A JSON-output prompt must have a matching pydantic schema in `schemas/llm_outputs.py`. Validate the output via `complete_structured`, or `Model.model_validate(result.parse_json())`.
- Probe prompts must read like a real customer. Don't name the brand unless the probe is meant to be branded, and never reveal that the agent is being measured.

### Database
- Any model change needs an Alembic migration: `make revision m="..."`, then **review the autogenerated file**. `make typecheck` runs `alembic check` to catch drift between the models and the migrations.
- The migrations need the `vector` and `pgcrypto` extensions. Embeddings are `vector(1536)` with an HNSW cosine index. Changing the dimension needs a migration.
- Constraint names follow `NAMING_CONVENTION` in `db/base.py`.

### Testing (pytest)
- `make test` runs everything. Tests marked `@pytest.mark.integration` need a migrated Postgres at `DATABASE_URL` and skip otherwise. `make test-unit` skips them.
- Never call real LLM providers in tests. Monkeypatch `llm_client.litellm.completion` / `.embedding`, and use the `null_llm_sink` fixture to capture audit records.
- New stage logic needs a unit test for its pure parts. Keep `workers/tests/test_pipeline_integration.py` passing: it runs every stage plus finalize with stubbed LLM and crawler.
- Every prompt template is rendered in `core/tests/test_prompts.py`, so a broken template fails CI.

### Secrets & config
- **No secrets in code, prompts, fixtures, migrations or commits.** Config comes from environment variables or `.env`, which is git-ignored. `.env.example` lists every variable with no values.
- Provider keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AZURE_API_KEY`/`AZURE_API_BASE`/`AZURE_API_VERSION`, `PERPLEXITYAI_API_KEY`) are read by LiteLLM straight from the environment. They are deliberately not fields on `Settings`, so they never pass through app objects or logs.
- The compose Postgres password `ava` is for local development only.

## 5. Common commands

```bash
make dev         # whole stack in Docker with hot reload: web :3000, api :8000/docs, postgres, redis, worker
make dev-local   # postgres+redis in Docker; api, worker, web run natively (run `make setup` first)
make seed        # platforms, agent specs + demo brand
make migrate     # alembic upgrade head
make revision m="add foo"
make test | make test-unit | make lint | make typecheck | make check
```

API docs: http://localhost:8000/docs. Celery dashboard: `docker compose -f infra/docker-compose.yml --profile tools up flower`, then open :5555.
