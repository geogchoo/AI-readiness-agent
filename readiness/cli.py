"""Run an assessment from the terminal.

    uv run python -m readiness.cli "Pfizer"
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from langgraph.types import Command

from readiness import config
from readiness.graph import build_graph, pending_interrupt


def show(payload: dict) -> None:
    print(f"\n=== {payload['client']} (run {payload['run_id']}) ===")
    print(payload["summary"]["headline"])
    for s in payload["scores"]:
        score = s["score"] if s["score"] is not None else "n/a"
        n = len(payload["findings"].get(s["dimension"], []))
        print(f"  {s['dimension']:<24} {score!s:>3}  ({s['confidence']}, {n} sources)")
    print("Next steps:")
    for step in payload["summary"]["next_steps"]:
        print(f"  - {step}")


def ask_decision(payload: dict) -> dict:
    action = input("\nApprove and save to Google Sheet? [y/N] ").strip().lower()
    if action != "y":
        return {"action": "reject"}
    reviewer = input("Your name (recorded as approver): ").strip() or "reviewer"
    overrides = {}
    for s in payload["scores"]:
        new = input(f"Override '{s['dimension']}' (Enter to keep {s['score']}): ").strip()
        if new:
            reason = input("  Reason: ").strip() or "reviewer judgement"
            overrides[s["dimension"]] = {"score": int(new) if new.isdigit() else None, "reason": reason}
    return {"action": "approve", "reviewer": reviewer, "overrides": overrides}


async def main(client: str) -> None:
    if missing := config.missing_settings():
        sys.exit(f"Missing settings in .env: {', '.join(missing)}")
    graph = build_graph()
    cfg = {"configurable": {"thread_id": uuid.uuid4().hex}}
    print(f"Assessing {client}... (planning, researching 6 dimensions, scoring)")
    result = await graph.ainvoke({"client": client}, cfg)
    payload = pending_interrupt(result)
    if payload is None:
        sys.exit("Graph ended without reaching approval.")
    show(payload)
    result = await graph.ainvoke(Command(resume=ask_decision(payload)), cfg)
    print(f"\nStatus: {result['status']}")
    if result.get("write_result"):
        print(result["write_result"])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Usage: uv run python -m readiness.cli "<public company name>"')
    asyncio.run(main(" ".join(sys.argv[1:])))
