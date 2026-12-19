"""Shared data shapes: research plan, evidence, scores and the approval decision."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DIMENSIONS = [
    "Strategy & leadership",
    "Data foundations",
    "Technology & platforms",
    "Talent & skills",
    "Governance & risk",
    "Use-case portfolio",
]


# ---------- coordinator ----------

class DimensionPlan(BaseModel):
    dimension: str
    queries: list[str] = Field(description="2-3 web search queries for this dimension", min_length=1, max_length=3)


class ResearchPlan(BaseModel):
    plan: list[DimensionPlan]


# ---------- web search agent ----------

class Evidence(BaseModel):
    finding: str = Field(description="One factual sentence taken from a search result")
    source_title: str
    source_url: str
    published_date: str = Field(default="", description="As shown in the result, or ''")


class DimensionFindings(BaseModel):
    dimension: str
    evidence: list[Evidence] = Field(description="Empty list if no public evidence was found")


# ---------- RAG scoring agent ----------

class DimensionScore(BaseModel):
    dimension: str
    score: int | None = Field(default=None, ge=1, le=5, description="null = insufficient public evidence")
    confidence: Literal["High", "Medium", "Low"]
    rationale: str = Field(description="Why this level: cite the framework level descriptor and the evidence")
    framework_refs: list[str] = Field(default_factory=list, description="Framework sections used")


# ---------- coordinator summary ----------

class AssessmentSummary(BaseModel):
    headline: str = Field(description="One sentence overall view")
    next_steps: list[str] = Field(max_length=3)


# ---------- human approval ----------

class Override(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)
    reason: str


class ApprovalDecision(BaseModel):
    action: Literal["approve", "reject"]
    reviewer: str = ""
    overrides: dict[str, Override] = Field(default_factory=dict, description="Keyed by dimension")
