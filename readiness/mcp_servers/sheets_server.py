"""Custom Google Sheets MCP server (stdio).

Exposes only the tools this project needs (least privilege):
  read tools : get_sheet_info, read_findings
  write tools: write_findings, write_scores   (both require approved_by = the human reviewer)

Run standalone for debugging:  uv run python -m readiness.mcp_servers.sheets_server
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from readiness import config
from readiness.google_clients import get_worksheet, service_account_email

mcp = FastMCP("readiness-sheets", log_level="WARNING")

FINDINGS_HEADERS = ["timestamp_utc", "run_id", "client", "dimension", "finding",
                    "source_title", "source_url", "published_date", "approved_by"]
SCORES_HEADERS = ["timestamp_utc", "run_id", "client", "dimension", "ai_score", "final_score",
                  "confidence", "rationale", "overridden", "override_reason", "approved_by"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_approval(approved_by: str) -> None:
    if not approved_by or not approved_by.strip():
        raise PermissionError("Write refused: approved_by is required (human approval step).")


def _cell(value: Any) -> str | int | float:
    return "" if value is None else value


@mcp.tool()
def get_sheet_info() -> dict[str, Any]:
    """Return the findings sheet URL and tab names this server writes to."""
    return {"url": config.sheet_url(), "tabs": [config.FINDINGS_TAB, config.SCORES_TAB],
            "service_account": service_account_email()}


@mcp.tool()
def read_findings(client: str) -> list[dict[str, Any]]:
    """Read previously saved findings for a client (case-insensitive match)."""
    ws = get_worksheet(config.FINDINGS_TAB, FINDINGS_HEADERS)
    return [r for r in ws.get_all_records() if str(r.get("client", "")).lower() == client.lower()]


@mcp.tool()
def write_findings(client: str, run_id: str, findings: list[dict[str, Any]], approved_by: str) -> dict[str, Any]:
    """Append approved web search findings. Call ONLY after human approval.
    Each finding: {"dimension", "finding", "source_title", "source_url", "published_date"}."""
    _require_approval(approved_by)
    ts = _now()
    rows = [[ts, run_id, client, f["dimension"], f["finding"], f.get("source_title", ""),
             f.get("source_url", ""), f.get("published_date", ""), approved_by] for f in findings]
    if rows:
        get_worksheet(config.FINDINGS_TAB, FINDINGS_HEADERS).append_rows(rows, value_input_option="RAW")
    return {"status": "ok", "rows_written": len(rows), "tab": config.FINDINGS_TAB}


@mcp.tool()
def write_scores(client: str, run_id: str, scores: list[dict[str, Any]], approved_by: str) -> dict[str, Any]:
    """Append approved readiness scores. Call ONLY after human approval.
    Each score: {"dimension", "ai_score", "final_score", "confidence", "rationale", "overridden", "override_reason"}."""
    _require_approval(approved_by)
    ts = _now()
    rows = [[ts, run_id, client, s["dimension"], _cell(s.get("ai_score")), _cell(s.get("final_score")),
             s.get("confidence", ""), s.get("rationale", ""), "yes" if s.get("overridden") else "no",
             s.get("override_reason") or "", approved_by] for s in scores]
    if rows:
        get_worksheet(config.SCORES_TAB, SCORES_HEADERS).append_rows(rows, value_input_option="RAW")
    return {"status": "ok", "rows_written": len(rows), "tab": config.SCORES_TAB}


if __name__ == "__main__":
    mcp.run(transport="stdio")
