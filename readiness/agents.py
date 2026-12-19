"""The agents. Each function is one agent call; graph.py decides when each runs.

- plan_research      coordinator: plans 2-3 search queries per dimension
- research_dimension web search agent (Tavily) -> DimensionFindings
- score_dimension    RAG agent: scores against the framework -> DimensionScore
- summarize          coordinator: headline + next steps
- write_to_sheet     MCP agent: saves approved results through the Google Sheets MCP server
"""

from __future__ import annotations

import json
from typing import Any

from langchain.agents import create_agent
from langchain_core.tools import StructuredTool
from langchain_tavily import TavilySearch

from readiness.framework_rag import search_framework, search_framework_text
from readiness.llm import get_llm
from readiness.mcp_servers.client import get_sheet_tools
from readiness.schemas import (
    DIMENSIONS,
    AssessmentSummary,
    DimensionFindings,
    DimensionPlan,
    DimensionScore,
    ResearchPlan,
)

# ---------- coordinator: plan ----------

PLAN_PROMPT = """You coordinate an AI readiness assessment of {client} based on PUBLIC information only.
For each dimension below, write 2-3 specific web search queries likely to surface public evidence
(annual reports, press releases, job postings, partnerships, responsible-AI statements, product launches).
Dimensions: {dimensions}"""


async def plan_research(client: str) -> list[DimensionPlan]:
    llm = get_llm("coordinator").with_structured_output(ResearchPlan)
    plan: ResearchPlan = await llm.ainvoke(PLAN_PROMPT.format(client=client, dimensions="; ".join(DIMENSIONS)))
    by_dim = {p.dimension: p for p in plan.plan}
    # Guarantee every dimension is covered, even if the model skipped one.
    return [by_dim.get(d, DimensionPlan(dimension=d, queries=[f"{client} {d} AI"])) for d in DIMENSIONS]


# ---------- web search agent ----------

WEB_PROMPT = """You are a research agent. Find PUBLIC evidence about one AI readiness dimension of a company.
Use the search tool with the suggested queries (adapt them if results are poor; at most 4 searches).
Return only facts that appear in search results, each with its exact source URL and title.
If nothing relevant is found, return an empty evidence list. Never infer or invent."""


async def research_dimension(client: str, dimension: str, queries: list[str]) -> DimensionFindings:
    agent = create_agent(
        get_llm("agent"),
        [TavilySearch(max_results=5)],
        system_prompt=WEB_PROMPT,
        response_format=DimensionFindings,
        name="web_search_agent",
    )
    task = f"Company: {client}\nDimension: {dimension}\nSuggested queries:\n- " + "\n- ".join(queries)
    result = await agent.ainvoke({"messages": [{"role": "user", "content": task}]})
    findings: DimensionFindings = result["structured_response"]
    findings.dimension = dimension
    return findings


# ---------- RAG scoring agent ----------

RAG_PROMPT = """You are a scoring agent. Score a company on ONE dimension of the internal AI maturity framework.
1. Call search_framework with section='Scoring rules', then with section='<the dimension>' to get the level descriptors.
2. Compare ONLY the evidence provided against the descriptors. Do not use outside knowledge.
3. Follow the scoring rules exactly. No evidence means score null and Low confidence.
4. In the rationale, quote the level descriptor you matched and the evidence that supports it."""


async def score_dimension(client: str, dimension: str, evidence: list[dict[str, Any]]) -> DimensionScore:
    agent = create_agent(
        get_llm("agent"),
        [search_framework],
        system_prompt=RAG_PROMPT,
        response_format=DimensionScore,
        name="rag_scoring_agent",
    )
    task = f"Company: {client}\nDimension: {dimension}\nEvidence (JSON):\n{json.dumps(evidence, indent=1)}"
    result = await agent.ainvoke({"messages": [{"role": "user", "content": task}]})
    score: DimensionScore = result["structured_response"]
    score.dimension = dimension
    return score


# ---------- coordinator: summary ----------

SUMMARY_PROMPT = """Summarise this AI readiness assessment of {client} for a consultant.
Scores (null = insufficient public evidence):
{scores}

Framework guidance on next steps:
{guidance}

Write a one-sentence headline and at most 3 next steps, starting with the lowest-scoring dimensions
that have High or Medium confidence. Use only the framework guidance for next steps."""


async def summarize(client: str, scores: list[dict[str, Any]]) -> AssessmentSummary:
    guidance = search_framework_text("recommended next steps", section="Recommended next steps by dimension", k=1)
    llm = get_llm("coordinator").with_structured_output(AssessmentSummary)
    return await llm.ainvoke(SUMMARY_PROMPT.format(
        client=client,
        scores=json.dumps([{k: s[k] for k in ("dimension", "score", "confidence")} for s in scores], indent=1),
        guidance=guidance[0]["content"] if guidance else "(none found)",
    ))


# ---------- MCP agent ----------

MCP_PROMPT = """You are the records agent. A human has approved an AI readiness assessment.
Save it to the Google Sheet: call save_approved_findings, then save_approved_scores, then get_sheet_info.
Finish with one line stating the rows written to each tab and the sheet URL."""


async def write_to_sheet(
    client: str, run_id: str, findings: list[dict[str, Any]], scores: list[dict[str, Any]], reviewer: str
) -> str:
    """The agent decides the calls; the approved data is injected by the wrapper tools, so the
    LLM never retypes (or alters) the approved rows."""
    mcp_tools = await get_sheet_tools()

    async def save_approved_findings() -> str:
        """Write the approved web search findings to the Findings tab."""
        res = await mcp_tools["write_findings"].ainvoke(
            {"client": client, "run_id": run_id, "findings": findings, "approved_by": reviewer})
        return str(res)

    async def save_approved_scores() -> str:
        """Write the approved scores (with any human overrides) to the Scores tab."""
        res = await mcp_tools["write_scores"].ainvoke(
            {"client": client, "run_id": run_id, "scores": scores, "approved_by": reviewer})
        return str(res)

    tools = [
        StructuredTool.from_function(coroutine=save_approved_findings, name="save_approved_findings",
                                     description=save_approved_findings.__doc__),
        StructuredTool.from_function(coroutine=save_approved_scores, name="save_approved_scores",
                                     description=save_approved_scores.__doc__),
        mcp_tools["get_sheet_info"],
    ]
    agent = create_agent(get_llm("agent"), tools, system_prompt=MCP_PROMPT, name="sheets_mcp_agent")
    result = await agent.ainvoke({"messages": [{"role": "user", "content": f"Save the approved assessment of {client}."}]})
    return result["messages"][-1].content
