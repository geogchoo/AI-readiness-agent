"""Google auth (service account) plus helpers for Docs (read) and Sheets (read/write)."""

from __future__ import annotations

from functools import lru_cache

import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

from readiness import config


@lru_cache(maxsize=1)
def get_credentials() -> Credentials:
    path = config.GOOGLE_SERVICE_ACCOUNT_FILE
    if not path.exists():
        raise FileNotFoundError(f"Service account key not found at {path}. See README 'Google setup'.")
    return Credentials.from_service_account_file(str(path), scopes=config.GOOGLE_SCOPES)


def service_account_email() -> str:
    return get_credentials().service_account_email


# ---------- Google Docs ----------

def _runs_text(elements: list[dict]) -> str:
    return "".join(e.get("textRun", {}).get("content", "") for e in elements)


def doc_to_markdown(doc: dict) -> str:
    """Convert a Google Docs API document into simple markdown.

    Heading styles become #, ## ...; bulleted paragraphs become '- '; tables become 'a | b' rows.
    """
    lines: list[str] = []
    for block in doc.get("body", {}).get("content", []):
        if "paragraph" in block:
            para = block["paragraph"]
            text = _runs_text(para.get("elements", [])).strip()
            if not text:
                continue
            style = para.get("paragraphStyle", {}).get("namedStyleType", "NORMAL_TEXT")
            if style == "TITLE":
                lines.append(f"# {text}")
            elif style.startswith("HEADING_"):
                level = int(style.split("_")[1])
                lines.append(f"{'#' * level} {text}")
            elif "bullet" in para:
                lines.append(f"- {text}")
            else:
                lines.append(text)
        elif "table" in block:
            for row in block["table"].get("tableRows", []):
                cells = []
                for cell in row.get("tableCells", []):
                    cell_text = " ".join(
                        _runs_text(c["paragraph"].get("elements", [])).strip()
                        for c in cell.get("content", []) if "paragraph" in c
                    )
                    cells.append(cell_text.strip())
                lines.append(" | ".join(cells))
    return "\n\n".join(lines)


def fetch_doc_markdown(doc_id: str) -> str:
    service = build("docs", "v1", credentials=get_credentials(), cache_discovery=False)
    doc = service.documents().get(documentId=doc_id).execute()
    return doc_to_markdown(doc)


# ---------- Google Sheets ----------

@lru_cache(maxsize=1)
def get_sheets_client() -> gspread.Client:
    return gspread.authorize(get_credentials())


def get_worksheet(tab: str, headers: list[str]) -> gspread.Worksheet:
    """Open a tab in the findings sheet, creating it with headers if needed."""
    if not config.FINDINGS_SHEET_ID:
        raise RuntimeError("Set FINDINGS_SHEET_ID in .env")
    spreadsheet = get_sheets_client().open_by_key(config.FINDINGS_SHEET_ID)
    try:
        ws = spreadsheet.worksheet(tab)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=tab, rows=1000, cols=len(headers))
    if ws.row_values(1) != headers:
        ws.update([headers], "A1")
    return ws
