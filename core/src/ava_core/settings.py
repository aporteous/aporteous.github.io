"""Typed application settings, loaded from environment variables / `.env`.

Provider API keys (OPENAI_API_KEY, ANTHROPIC_API_KEY, ...) are deliberately NOT
modelled here: LiteLLM reads them straight from the environment, so they never
pass through application objects or logs.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = Field(default="dev", description="dev | test | staging | prod")
    log_level: str = "INFO"
    log_json: bool = False

    database_url: str = "postgresql+psycopg://ava:ava@localhost:5432/ava"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    prompts_dir: Path = _REPO_ROOT / "prompts"

    # LLM gateway (LiteLLM)
    llm_judge_model: str = "openai/gpt-4o-mini"
    llm_extraction_model: str = "openai/gpt-4o-mini"
    llm_embedding_model: str = "openai/text-embedding-3-small"
    llm_timeout_s: float = 120.0
    llm_num_retries: int = 2
    llm_log_prompt_text: bool = Field(
        default=True,
        description="Persist full rendered prompts/responses in llm_calls. Disable for "
        "tenants with strict data-retention needs; hashes are always stored.",
    )

    # Crawling (Playwright)
    crawl_max_pages: int = 150
    crawl_timeout_ms: int = 20_000
    crawl_user_agent: str = "AgentVisibilityAnalyser/0.1 (+https://example.com/bot)"
    crawl_robots_token: str = Field(
        default="AgentVisibilityAnalyser", description="User-agent token matched against robots.txt"
    )
    crawl_concurrency: int = 4
    crawl_render_js: bool = Field(
        default=True, description="Render pages in Playwright and store rendered HTML"
    )
    crawl_chromium_executable: str | None = Field(
        default=None, description="Override Chromium binary (when Playwright's own isn't installed)"
    )
    crawl_max_crawl_delay_s: float = 5.0
    crawl_max_sitemap_urls: int = 5_000

    # Ingestion: chunking, embedding, evidence selection
    chunk_target_tokens: int = 350
    chunk_max_tokens: int = 500
    chunk_overlap_tokens: int = 50
    embed_batch_size: int = 64
    evidence_char_budget: int = 60_000

    # API
    api_cors_origins: list[str] = ["http://localhost:3000"]

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
