# CLAUDE.md — Agent Visibility Analyser

A SaaS tool that measures how well a company's customer proposition is **found, understood and selected by AI agents** (ChatGPT/OpenAI, Claude/Anthropic, Gemini, Azure OpenAI, Perplexity), and whether those agents can then **act** on it.

Read this file before changing code. It covers the domain model, how the code is laid out, and the rules every change must follow.

---

## 1. The 6-stage agent funnel

Every measurement belongs to one stage. The stages are ordered: each one depends on the stages before it. The canonical enum is `ava_core.funnel.FunnelStage`.

| # | Stage | Question | How we measure it | Worker module |
|---|---|---|---|---|
| 1 | **Build** | Is the proposition *machine-legible at source*? | Run the **ingestion pipeline** (§3a). Score JSON-LD, meta descriptions, a single H1, substantive text, **server rendering** (key content without JS), whether robots.txt lets AI crawlers in (GPTBot, ClaudeBot, PerplexityBot, …), `/llms.txt`, and profile completeness. The extracted **PropositionProfile** is the ground truth for later stages. | `stages/build.py`, `ingestion/` |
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
| **Brand** | The company/proposition being measured: `root_url`, `primary_domain` (derived from it), market `country` (ISO 3166-1 alpha-2) and `language` (BCP 47), `aliases`, `market_description` | has many Pages, Competitors, Personas, Intents, PropositionProfiles, Runs, IngestionJobs |
| **Page** | A crawled page on the brand's own site. Holds **raw HTML and Playwright-rendered HTML** (deferred columns), `page_type`, `js_dependent` + `js_only_signals`, `meta`, `schema_entities` (Organization, Product, Offer, AggregateRating, LocalBusiness, FAQPage), text and `signals`. Unique on `(brand_id, url)`. | Brand; IngestionJob; has many PageChunks |
| **PropositionProfile** | Versioned ground truth for the proposition. `data` holds the canonical `PropositionProfileData`, where **every fact cites the URL(s) of the page it came from**. The flat columns (summary, value_propositions, …) are a derived view used by Read/Act. `citation_report` lists dropped or unverified citations. Only **one `is_current`** per brand. `source` is `extracted` or `human`, and a human profile is never overwritten by an extraction. | Brand, Run, IngestionJob |
| **Competitor** | A named alternative (`domain`, `aliases`) used for share of voice. `status` is `suggested` (proposed by `competitor_finder`, awaiting the user), `confirmed` or `rejected`. Rejected competitors are kept, so they are never re-suggested, and are excluded from scoring. `source` is `user` or `competitor_finder`. | Brand |
| **Persona** | A simulated customer on whose behalf an agent acts | Brand |
| **Intent** | A customer need or task posed to agents. `category` is discovery / comparison / branded / task. `target_stages` limits which stages use it (empty = all). | Brand, optional Persona |
| **Platform** | A provider surface: `openai`, `anthropic`, `gemini`, `azure_openai`, `perplexity` | has many AgentSpecs |
| **AgentSpec** | A concrete agent under test: platform + LiteLLM `model` string + `params` + `use_web_search` + optional system prompt. Versioned by `(name, version)`. | Platform |
| **Run** | One analysis of a brand across the selected stages and agents. Holds `status`, `config`, `prompt_versions` used, and `total_cost_usd`. | Brand; has many Observations and Scores; one Report |
| **Observation** | One data point: one agent's response to one probe (prompt name/version, response, citations, `parsed` output, `brand_mentioned`, `brand_rank`, `metrics.value` from 0 to 1, `error`) | Run, AgentSpec, Intent, Persona, Page, LLMCall |
| **Score** | An aggregated metric for a run. `stage = NULL` means overall. `dimension` is `stage_score`, `share_of_voice` or `overall`. Can be per platform or per competitor. | Run, Brand, Platform, Competitor |
| **Report** | Output for a run: score table, highlights and an LLM executive summary | Run (1:1), Brand |
| *LLMCall* | Supporting audit table. One row per LLM call, written by `llm_client`. | Run |
| *IngestionJob* | Supporting table. One crawl + extraction of a brand's site: `status`, `root_url`, `max_pages`, `config` (market, suggest_competitors), `site` (robots, sitemaps, feeds, llms.txt), `stats`, `error`. Linked to a Run when it is that run's Build stage. | Brand, Run |
| *PageChunk* | Supporting table. A heading-aware text chunk of a Page with a `vector(1536)` embedding (HNSW cosine index), used for evidence retrieval. | Page, Brand |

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

### 3a. Ingestion worker (`workers/src/ava_workers/ingestion/`)

`POST /v1/brands {root_url, market?: {country, language}, name?, max_pages=150}` creates the brand and an `IngestionJob`, then enqueues `ava.ingest_brand` on the `crawl` queue. `pipeline.run_ingestion(job_id)` does the work. The Build stage calls the same function (with competitor suggestions off), so there is one crawler.

1. **Crawl** (`crawler.py`). Fetches robots.txt (Protego: wildcards, Allow, Crawl-delay), `/llms.txt`, and sitemaps (from robots or `/sitemap.xml`; index, gzip, text). It then probes well-known product feeds. **robots.txt is checked on every fetch, including each redirect hop**, which is why redirects are followed manually.
   - The frontier is a priority queue (`urls.py`): home > pricing, delivery, returns > about, FAQ, store locator, loyalty > category > product > other > legal > blog.
   - Products, categories, blog and other pages have soft quotas. Locale folders matching the market get a boost; other locales are demoted.
   - Cart, checkout, login, account and search pages are never crawled. The seed is fetched alone first, so its links can set priorities.
   - Each page is fetched twice: **raw** (httpx, which is what most AI crawlers see) and **rendered** (Playwright Chromium; images, media and fonts blocked).
2. **Extract** (`html.py`, `jsonld.py`). Pulls meta, OG and twitter tags, canonical, hreflang, h1, links, feed links and prices. JSON-LD is flattened (`@graph`, nested objects, schema.org subtypes) into buckets. Text is split into heading sections, with nav, header, footer and aside dropped when there is no `<main>`.
3. **JS dependence** (`jsdiff.py`). A page is flagged when key content appears only after rendering: main text, h1, title, price, a JSON-LD type, or the navigation links.
4. **Store** pages (upsert) → **chunk** (`chunking.py`, ~350-token target) → **embed** into `page_chunks`. Embedding failures are warnings, not errors.
5. **Evidence** (`evidence.py`): the home page, schema.org digests, a quota-based pass over page types, then **pgvector retrieval** per facet (pricing, delivery, returns, loyalty, …). Everything is packed under `EVIDENCE_CHAR_BUDGET`.
6. **`prompts/proposition_extractor.md`** → `PropositionProfileData`. Then **`citations.validate_citations`**: citations are rewritten to stored page URLs, facts with no crawled source URL are dropped, and quotes not found on the cited page are reported. Saved as a new profile version.
7. **`prompts/competitor_finder.md`** → 5–10 suggestions. The brand itself, existing competitors (including rejected ones) and duplicates are filtered out, and the rest are saved with `status='suggested'`.

A crawl that fetches nothing, or a failed extraction, marks the job `failed` and keeps whatever pages were stored. Re-running a job is safe.

Endpoints: `POST /v1/brands`, `POST|GET /v1/brands/{id}/ingestions`, `GET /v1/ingestions/{id}`, `GET /v1/brands/{id}/profile`, and `GET|POST /v1/brands/{id}/competitors` + `PATCH|DELETE …/competitors/{cid}` (`{"status": "confirmed"|"rejected"}` or edits).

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
- Prompts live only in `/prompts` with YAML front-matter, either as `<group>/<name>.v<N>.md` (pinned) or as `<name>.md` (current version, with older versions archived as `<name>.v<N>.md`). **No prompt strings in Python.** Load them with `get_registry().get(name).render(**vars)`.
- **Never edit a version that has been used in a run.** Bump the version as described in `prompts/README.md`. Runs record `(name, version)` on every Observation and LLMCall.
- A JSON-output prompt must have a matching pydantic schema in `schemas/llm_outputs.py`. Validate the output via `complete_structured`, or `Model.model_validate(result.parse_json())`. If the prompt embeds the JSON schema (`output_schema:` in its front-matter), a test checks that the schema equals the model's. Regenerate it with `uv run python -m ava_core.schemas.export <Model>`.
- Facts extracted from a brand's site must cite the URL they came from, and those citations are validated in code. Never trust the model's citations without checking them.
- Probe prompts must read like a real customer. Don't name the brand unless the probe is meant to be branded, and never reveal that the agent is being measured.

### Database
- Any model change needs an Alembic migration: `make revision m="..."`, then **review the autogenerated file**. `make typecheck` runs `alembic check` to catch drift between the models and the migrations.
- The migrations need the `vector` and `pgcrypto` extensions. Embeddings are `vector(1536)` with an HNSW cosine index. Changing the dimension needs a migration.
- Constraint names follow `NAMING_CONVENTION` in `db/base.py`.

### Testing (pytest)
- `make test` runs everything. Tests marked `@pytest.mark.integration` need a migrated Postgres at `DATABASE_URL` and skip otherwise. `make test-unit` skips them.
- Never call real LLM providers in tests. Monkeypatch `llm_client.litellm.completion` / `.embedding`, and use the `null_llm_sink` fixture to capture audit records.
- New stage logic needs a unit test for its pure parts. Keep `workers/tests/test_pipeline_integration.py` passing: it runs every stage plus finalize with a stubbed LLM, and Build crawls a fixture site.
- Crawler and ingestion tests use **two fixture sites saved locally** (`workers/tests/fixtures/sites/`, described in `fixtures/README.md`), served by `fixture_server.py` on 127.0.0.1. The server also records every requested path. Never crawl the live web in tests. Tests that need Chromium use the `browser_available` fixture and skip without it. `fakes.py` holds the stub LLM, which answers from the evidence actually present in the prompt.
- Every prompt template is rendered in `core/tests/test_prompts.py`, so a broken template fails CI.

### Secrets & config
- **No secrets in code, prompts, fixtures, migrations or commits.** Config comes from environment variables or `.env`, which is git-ignored. `.env.example` lists every variable with no values.
- Provider keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AZURE_API_KEY`/`AZURE_API_BASE`/`AZURE_API_VERSION`, `PERPLEXITYAI_API_KEY`) are read by LiteLLM straight from the environment. They are deliberately not fields on `Settings`, so they never pass through app objects or logs.
- The compose Postgres password `ava` is for local development only.
- Raw and rendered HTML are stored in Postgres (TOAST-compressed, deferred columns). If storage becomes a problem, move them to object storage and keep only a key on `pages`.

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
