"""The LangGraph workflow with the coordinator's routing and the human approval step.

Flow:
  plan -> research -> review
  review -> research again (only dimensions with no evidence, at most once more)
  review -> score -> summarize -> approve (human interrupt)
  approve -> write_sheet -> END   (approved)
  approve -> END                  (rejected)
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from readiness import agents
from readiness.schemas import DIMENSIONS, ApprovalDecision

MAX_RESEARCH_ROUNDS = 2
CONCURRENCY = 3  # parallel agent calls; keeps within Tavily/OpenAI rate limits


class AssessmentState(TypedDict, total=False):
    client: str
    run_id: str
    plan: dict[str, list[str]]           # dimension -> queries
    findings: dict[str, list[dict]]      # dimension -> evidence dicts
    research_round: int
    dims_to_research: list[str]
    scores: list[dict]
    summary: dict
    decision: dict
    final_scores: list[dict]
    write_result: str
    status: str


async def _gather_limited(coros):
    sem = asyncio.Semaphore(CONCURRENCY)

    async def run(c):
        async with sem:
            return await c

    return await asyncio.gather(*(run(c) for c in coros))


# ---------- nodes ----------

async def plan_node(state: AssessmentState) -> dict:
    plan = await agents.plan_research(state["client"])
    return {
        "run_id": state.get("run_id") or uuid.uuid4().hex[:8],
        "plan": {p.dimension: p.queries for p in plan},
        "dims_to_research": list(DIMENSIONS),
        "findings": {},
        "research_round": 0,
        "status": "researching",
    }


async def research_node(state: AssessmentState) -> dict:
    dims = state["dims_to_research"]
    retry = state.get("research_round", 0) > 0
    results = await _gather_limited(
        agents.research_dimension(
            state["client"], d,
            state["plan"][d] + ([f"{state['client']} {d.lower()} artificial intelligence"] if retry else []),
        )
        for d in dims
    )
    findings = dict(state.get("findings", {}))
    for r in results:
        findings[r.dimension] = [e.model_dump() for e in r.evidence]
    return {"findings": findings, "research_round": state.get("research_round", 0) + 1}


def review_node(state: AssessmentState) -> dict:
    """Coordinator check: which dimensions still have no evidence?"""
    empty = [d for d in DIMENSIONS if not state["findings"].get(d)]
    return {"dims_to_research": empty}


def route_after_review(state: AssessmentState) -> str:
    if state["dims_to_research"] and state["research_round"] < MAX_RESEARCH_ROUNDS:
        return "research"
    return "score"


async def score_node(state: AssessmentState) -> dict:
    results = await _gather_limited(
        agents.score_dimension(state["client"], d, state["findings"].get(d, [])) for d in DIMENSIONS
    )
    return {"scores": [s.model_dump() for s in results], "status": "scored"}


async def summarize_node(state: AssessmentState) -> dict:
    summary = await agents.summarize(state["client"], state["scores"])
    return {"summary": summary.model_dump(), "status": "awaiting_approval"}


def approve_node(state: AssessmentState) -> dict:
    """Pause for a human. Resume with Command(resume=<ApprovalDecision as dict>)."""
    raw = interrupt({
        "client": state["client"],
        "run_id": state["run_id"],
        "summary": state["summary"],
        "scores": state["scores"],
        "findings": state["findings"],
    })
    decision = ApprovalDecision.model_validate(raw)
    final_scores = []
    for s in state["scores"]:
        ov = decision.overrides.get(s["dimension"])
        final_scores.append({
            "dimension": s["dimension"],
            "ai_score": s["score"],
            "final_score": ov.score if ov else s["score"],
            "confidence": s["confidence"],
            "rationale": s["rationale"],
            "overridden": ov is not None,
            "override_reason": ov.reason if ov else None,
        })
    return {"decision": decision.model_dump(), "final_scores": final_scores,
            "status": "approved" if decision.action == "approve" else "rejected"}


def route_after_approval(state: AssessmentState) -> str:
    return "write_sheet" if state["decision"]["action"] == "approve" else END


async def write_sheet_node(state: AssessmentState) -> dict:
    rows = [{"dimension": d, **e} for d in DIMENSIONS for e in state["findings"].get(d, [])]
    reviewer = state["decision"].get("reviewer") or "reviewer"
    message = await agents.write_to_sheet(state["client"], state["run_id"], rows, state["final_scores"], reviewer)
    return {"write_result": message, "status": "saved"}


# ---------- graph ----------

def build_graph(checkpointer=None):
    g = StateGraph(AssessmentState)
    g.add_node("plan", plan_node)
    g.add_node("research", research_node)
    g.add_node("review", review_node)
    g.add_node("score", score_node)
    g.add_node("summarize", summarize_node)
    g.add_node("approve", approve_node)
    g.add_node("write_sheet", write_sheet_node)

    g.add_edge(START, "plan")
    g.add_edge("plan", "research")
    g.add_edge("research", "review")
    g.add_conditional_edges("review", route_after_review, ["research", "score"])
    g.add_edge("score", "summarize")
    g.add_edge("summarize", "approve")
    g.add_conditional_edges("approve", route_after_approval, ["write_sheet", END])
    g.add_edge("write_sheet", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def pending_interrupt(result: dict[str, Any]) -> dict[str, Any] | None:
    """Return the approval payload if the graph is paused, else None."""
    items = result.get("__interrupt__") or []
    return items[0].value if items else None
