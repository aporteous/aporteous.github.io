"""FastAPI application entrypoint: `uvicorn ava_api.main:app`."""

from __future__ import annotations

from ava_core.log import configure_logging
from ava_core.settings import get_settings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ava_api.routers import brands, health, ingestions, platforms, runs


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="Agent Visibility Analyser API",
        version="0.1.0",
        description="Measures how AI agents find, understand and select a brand's proposition.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(brands.router, prefix="/v1")
    app.include_router(runs.router, prefix="/v1")
    app.include_router(ingestions.router, prefix="/v1")
    app.include_router(platforms.router, prefix="/v1")
    return app


app = create_app()
