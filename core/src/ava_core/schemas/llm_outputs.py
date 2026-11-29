"""Pydantic schemas for structured LLM outputs. Each matches a prompt in /prompts."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class CitedFact(BaseModel):
    """One fact about the brand, with the page URL(s) it came from."""

    value: str = Field(description="The fact, stated plainly in the site's language")
    source_urls: list[str] = Field(
        min_length=1, description="URL(s) of the evidence pages that state this fact"
    )
    quote: str | None = Field(
        default=None, description="Short verbatim snippet from the cited page supporting the fact"
    )


class PropositionProfileData(BaseModel):
    """proposition_extractor — the brand's customer proposition, every fact cited.

    This is the canonical PropositionProfile shape (stored in proposition_profiles.data).
    The JSON schema embedded in prompts/proposition_extractor.md must equal
    `PropositionProfileData.model_json_schema()` (enforced by a test).
    """

    brand_name: CitedFact | None = None
    summary: CitedFact | None = Field(
        default=None, description="What they sell, to whom, and why it's better (1-2 sentences)"
    )
    category: CitedFact | None = None
    value_propositions: list[CitedFact] = Field(default_factory=list)
    target_segments: list[CitedFact] = Field(default_factory=list)
    differentiators: list[CitedFact] = Field(default_factory=list)
    products_and_services: list[CitedFact] = Field(default_factory=list)
    pricing: list[CitedFact] = Field(default_factory=list)
    delivery: list[CitedFact] = Field(default_factory=list)
    returns: list[CitedFact] = Field(default_factory=list)
    loyalty: list[CitedFact] = Field(default_factory=list)
    locations: list[CitedFact] = Field(
        default_factory=list, description="Stores, service areas, markets served"
    )
    proof_points: list[CitedFact] = Field(
        default_factory=list,
        description="Ratings, reviews, awards, certifications, customer counts",
    )
    primary_actions: list[CitedFact] = Field(
        default_factory=list, description="What a customer does next: buy, subscribe, book, ..."
    )
    gaps: list[str] = Field(
        default_factory=list,
        description="Things a customer would expect to find but the evidence does not state",
    )


PROFILE_SCHEMA_VERSION = "1"

SCALAR_FACTS = ("brand_name", "summary", "category")
LIST_FACTS = (
    "value_propositions",
    "target_segments",
    "differentiators",
    "products_and_services",
    "pricing",
    "delivery",
    "returns",
    "loyalty",
    "locations",
    "proof_points",
    "primary_actions",
)


class CompetitorSuggestion(BaseModel):
    name: str
    domain: str | None = Field(default=None, description="Primary website domain, e.g. rival.com")
    rationale: str = Field(description="Why a customer of the brand would consider this instead")
    overlap: list[str] = Field(
        default_factory=list, description="Overlapping categories/products/segments"
    )
    confidence: float = Field(ge=0, le=1)


class CompetitorSuggestions(BaseModel):
    """competitor_finder — 5-10 likely competitors in the brand's market."""

    competitors: list[CompetitorSuggestion] = Field(min_length=1, max_length=10)

    @field_validator("competitors", mode="before")
    @classmethod
    def _cap(cls, value: object) -> object:
        return value[:10] if isinstance(value, list) else value


class RankedOption(BaseModel):
    name: str
    domain: str | None = None
    reason: str | None = None


class ShortlistOutput(BaseModel):
    """shortlist.consideration_set"""

    options: list[RankedOption]


class SelectionOutput(BaseModel):
    """select.choose_one"""

    choice: RankedOption
    runner_up: RankedOption | None = None
    rationale: str
    confidence: float = Field(ge=0, le=1)


class ClaimJudgement(BaseModel):
    claim: str
    verdict: str = Field(pattern="^(supported|missing|contradicted)$")
    evidence: str | None = None


class FidelityJudgement(BaseModel):
    """judge.proposition_fidelity"""

    claims: list[ClaimJudgement]
    hallucinations: list[str] = Field(default_factory=list)
    category_correct: bool
    overall: float = Field(ge=0, le=1, description="0 = wrong, 1 = fully faithful")


class ActJudgement(BaseModel):
    """judge.action_completion"""

    identified_correct_action: bool
    path_is_actionable: bool
    blockers: list[str] = Field(default_factory=list)
    overall: float = Field(ge=0, le=1)


class ExecutiveSummary(BaseModel):
    """report.executive_summary"""

    headline: str
    summary: str
    top_issues: list[str]
    recommendations: list[str]
