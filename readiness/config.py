"""Settings loaded from .env. Every module reads configuration from here."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _path(env_var: str, default: str) -> Path:
    p = Path(os.getenv(env_var, default))
    return p if p.is_absolute() else ROOT_DIR / p


def _clean(value: str | None) -> str:
    """Treat unset and [PLACEHOLDER] values as empty."""
    value = (value or "").strip()
    return "" if "PLACEHOLDER" in value else value


# Models [verify current OpenAI model names]
COORDINATOR_MODEL = _clean(os.getenv("COORDINATOR_MODEL"))
AGENT_MODEL = _clean(os.getenv("AGENT_MODEL"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# Google
GOOGLE_SERVICE_ACCOUNT_FILE = _path("GOOGLE_SERVICE_ACCOUNT_FILE", "credentials/service_account.json")
FRAMEWORK_DOC_ID = _clean(os.getenv("FRAMEWORK_DOC_ID"))
FINDINGS_SHEET_ID = _clean(os.getenv("FINDINGS_SHEET_ID"))
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/documents.readonly",
]

# Local
CHROMA_DIR = _path("CHROMA_DIR", "data/chroma")
CHROMA_COLLECTION = "ai_maturity_framework"
LOCAL_FRAMEWORK_FILE = ROOT_DIR / "framework" / "mock_ai_maturity_framework.md"

# Sheet tab names
FINDINGS_TAB = "Findings"
SCORES_TAB = "Scores"

REQUIRED = {
    "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
    "TAVILY_API_KEY": os.getenv("TAVILY_API_KEY"),
    "COORDINATOR_MODEL": COORDINATOR_MODEL,
    "AGENT_MODEL": AGENT_MODEL,
    "FINDINGS_SHEET_ID": FINDINGS_SHEET_ID,
}

DISCLAIMER = (
    "Demo project. Scores are generated from public web signals against a mock framework "
    "and are not a judgement of any company."
)


def missing_settings() -> list[str]:
    return [k for k, v in REQUIRED.items() if not _clean(v)]


def sheet_url() -> str:
    return f"https://docs.google.com/spreadsheets/d/{FINDINGS_SHEET_ID}/edit" if FINDINGS_SHEET_ID else ""
