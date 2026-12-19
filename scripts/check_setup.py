"""Health check. Run:  uv run python scripts/check_setup.py

Checks .env, the Google service account, access to the framework Doc and the findings Sheet,
the Sheets MCP server, and the RAG index. Makes no OpenAI or Tavily calls.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from readiness import config  # noqa: E402

OK, WARN, FAIL = "[ OK ]", "[WARN]", "[FAIL]"


def main() -> None:
    missing = config.missing_settings()
    print(f"{WARN if missing else OK} .env {'missing: ' + ', '.join(missing) if missing else 'complete'}")

    if not config.GOOGLE_SERVICE_ACCOUNT_FILE.exists():
        print(f"{FAIL} Service account key not found at {config.GOOGLE_SERVICE_ACCOUNT_FILE}")
    else:
        from readiness.google_clients import fetch_doc_markdown, get_sheets_client, service_account_email

        email = service_account_email()
        print(f"{OK} Service account: {email}  (share the Doc and Sheet with this email)")
        if config.FRAMEWORK_DOC_ID:
            try:
                md = fetch_doc_markdown(config.FRAMEWORK_DOC_ID)
                print(f"{OK} Framework Doc readable ({md.count(chr(10) + '## ') + md.startswith('## ')} Heading 2 sections)")
            except Exception as exc:  # noqa: BLE001
                print(f"{FAIL} Framework Doc: {exc}. Is the Docs API enabled and the Doc shared with {email}?")
        else:
            print(f"{WARN} FRAMEWORK_DOC_ID not set: RAG will use framework/mock_ai_maturity_framework.md")
        if config.FINDINGS_SHEET_ID:
            try:
                title = get_sheets_client().open_by_key(config.FINDINGS_SHEET_ID).title
                print(f"{OK} Findings Sheet accessible: '{title}'")
            except Exception as exc:  # noqa: BLE001
                print(f"{FAIL} Findings Sheet: {exc!r}. Is the Sheets API enabled and the Sheet shared (Editor) with {email}?")

    try:
        from readiness.mcp_servers.client import get_sheet_tools

        tools = asyncio.run(get_sheet_tools())
        print(f"{OK} Sheets MCP server tools: {', '.join(sorted(tools))}")
    except Exception as exc:  # noqa: BLE001
        print(f"{FAIL} Sheets MCP server: {exc!r}")

    print(f"{OK if config.CHROMA_DIR.exists() else WARN} RAG index "
          f"{'found' if config.CHROMA_DIR.exists() else 'not built: run uv run python -m readiness.framework_rag'}")


if __name__ == "__main__":
    main()
