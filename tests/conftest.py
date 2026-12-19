"""Shared fixture: replaces every agent call with a deterministic stub."""

from __future__ import annotations

import pytest

from readiness import agents
from readiness.schemas import DIMENSIONS, AssessmentSummary, DimensionFindings, DimensionPlan, DimensionScore, Evidence


@pytest.fixture()
def stub_agents(monkeypatch):
    calls = {"research": [], "written": None}

    async def plan(client):
        return [DimensionPlan(dimension=d, queries=[f"{client} {d}"]) for d in DIMENSIONS]

    async def research(client, dimension, queries):
        calls["research"].append(dimension)
        # Governance finds nothing the first time, something on the retry.
        if dimension == "Governance & risk" and calls["research"].count(dimension) == 1:
            return DimensionFindings(dimension=dimension, evidence=[])
        return DimensionFindings(dimension=dimension, evidence=[
            Evidence(finding=f"{dimension} fact", source_title="t", source_url="https://example.com")])

    async def score(client, dimension, evidence):
        return DimensionScore(dimension=dimension, score=3, confidence="Medium", rationale="matches level 3")

    async def summarize(client, scores):
        return AssessmentSummary(headline="Developing overall", next_steps=["Do X"])

    async def write(client, run_id, findings, scores, reviewer):
        calls["written"] = {"findings": findings, "scores": scores, "reviewer": reviewer}
        return "saved 6 findings and 6 scores"

    for name, fn in [("plan_research", plan), ("research_dimension", research), ("score_dimension", score),
                     ("summarize", summarize), ("write_to_sheet", write)]:
        monkeypatch.setattr(agents, name, fn)
    return calls
