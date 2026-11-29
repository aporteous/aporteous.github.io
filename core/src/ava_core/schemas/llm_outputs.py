"""Pydantic schemas for structured LLM outputs. Each matches a prompt in /prompts."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedProposition(BaseModel):
    """build.extract_proposition"""

    summary: str
    category: str | None = None
    value_propositions: list[str] = Field(default_factory=list)
    target_segments: list[str] = Field(default_factory=list)
    differentiators: list[str] = Field(default_factory=list)
    proof_points: list[str] = Field(default_factory=list)
    pricing: dict[str, str] = Field(default_factory=dict)
    primary_actions: list[str] = Field(default_factory=list)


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
