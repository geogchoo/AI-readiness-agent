"""MCP client for the Sheets server, via langchain-mcp-adapters."""

from __future__ import annotations

import sys

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from readiness import config

WRITE_TOOLS = {"write_findings", "write_scores"}


def get_mcp_client() -> MultiServerMCPClient:
    return MultiServerMCPClient({
        "sheets": {
            "transport": "stdio",
            "command": sys.executable,  # the uv venv's Python
            "args": ["-m", "readiness.mcp_servers.sheets_server"],
            "cwd": str(config.ROOT_DIR),
        }
    })


async def get_sheet_tools() -> dict[str, BaseTool]:
    tools = await get_mcp_client().get_tools()
    return {t.name: t for t in tools}
