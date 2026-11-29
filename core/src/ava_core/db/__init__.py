"""Database layer: SQLAlchemy 2.0 typed ORM models + session helpers."""

from ava_core.db.base import Base
from ava_core.db.models import (
    AgentSpec,
    Brand,
    Competitor,
    IngestionJob,
    Intent,
    LLMCall,
    Observation,
    Page,
    PageChunk,
    Persona,
    Platform,
    PropositionProfile,
    Report,
    Run,
    Score,
)
from ava_core.db.session import get_engine, get_session, session_scope

__all__ = [
    "AgentSpec",
    "Base",
    "Brand",
    "Competitor",
    "IngestionJob",
    "Intent",
    "LLMCall",
    "Observation",
    "Page",
    "PageChunk",
    "Persona",
    "Platform",
    "PropositionProfile",
    "Report",
    "Run",
    "Score",
    "get_engine",
    "get_session",
    "session_scope",
]
