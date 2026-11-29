"""The six-stage agent funnel and run lifecycle enums.

Order matters: each stage is conditional on the ones before it.
See CLAUDE.md for the definition of each stage.
"""

from __future__ import annotations

from enum import StrEnum


class FunnelStage(StrEnum):
    BUILD = "build"  # Is the proposition machine-legible at source?
    RETRIEVE = "retrieve"  # Do agents find and cite the brand's content for relevant intents?
    READ = "read"  # Do agents understand the proposition correctly?
    SHORTLIST = "shortlist"  # Does the brand make the agent's consideration set?
    SELECT = "select"  # Does the agent pick/recommend the brand?
    ACT = "act"  # Can the agent complete the customer's action with the brand?


FUNNEL_ORDER: tuple[FunnelStage, ...] = tuple(FunnelStage)


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PlatformKey(StrEnum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    AZURE_OPENAI = "azure_openai"
    PERPLEXITY = "perplexity"


class CompetitorStatus(StrEnum):
    SUGGESTED = "suggested"  # proposed by competitor_finder; user confirms/edits/rejects in UI
    CONFIRMED = "confirmed"
    REJECTED = "rejected"  # kept so it is never re-suggested; excluded from scoring


class PageType(StrEnum):
    HOME = "home"
    CATEGORY = "category"
    PRODUCT = "product"
    PRICING = "pricing"
    DELIVERY = "delivery"
    RETURNS = "returns"
    ABOUT = "about"
    FAQ = "faq"
    STORE_LOCATOR = "store_locator"
    LOYALTY = "loyalty"
    CONTACT = "contact"
    LEGAL = "legal"
    BLOG = "blog"
    OTHER = "other"
