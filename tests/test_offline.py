"""Offline tests: no OpenAI, Tavily or Google calls.   Run: uv run pytest"""

from __future__ import annotations

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langgraph.types import Command

from readiness import config, framework_rag, graph
from readiness.google_clients import doc_to_markdown
from readiness.mcp_servers import sheets_server
from readiness.schemas import DIMENSIONS


# ---------- framework / RAG ----------

def test_local_framework_splits_into_sections():
    md = config.LOCAL_FRAMEWORK_FILE.read_text(encoding="utf-8")
    sections = {d.metadata["section"] for d in framework_rag.split_framework(md, "local")}
    assert set(DIMENSIONS) <= sections
    assert "Scoring rules" in sections


def test_google_doc_json_to_markdown():
    doc = {"body": {"content": [
        {"paragraph": {"paragraphStyle": {"namedStyleType": "HEADING_2"}, "elements": [{"textRun": {"content": "Data foundations\n"}}]}},
        {"paragraph": {"bullet": {}, "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                       "elements": [{"textRun": {"content": "Level 1 (Nascent): nothing\n"}}]}},
        {"table": {"tableRows": [{"tableCells": [
            {"content": [{"paragraph": {"elements": [{"textRun": {"content": "Level 2\n"}}]}}]},
            {"content": [{"paragraph": {"elements": [{"textRun": {"content": "Exploring\n"}}]}}]},
        ]}]}},
    ]}}
    assert doc_to_markdown(doc) == "## Data foundations\n\n- Level 1 (Nascent): nothing\n\nLevel 2 | Exploring"


def test_framework_search_filters_by_section(tmp_path, monkeypatch):
    fake = DeterministicFakeEmbedding(size=64)
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(config, "FRAMEWORK_DOC_ID", "")
    monkeypatch.setattr(framework_rag, "get_embeddings", lambda: fake)
    assert framework_rag.build_index() >= 8
    hits = framework_rag.search_framework_text("level descriptors", section="Governance & risk")
    assert hits and all(h["section"] == "Governance & risk" for h in hits)


# ---------- Sheets MCP server ----------

class FakeWorksheet:
    def __init__(self):
        self.rows = []

    def append_rows(self, rows, value_input_option="RAW"):
        self.rows.extend(rows)


def test_sheet_writes_require_approval_and_append(monkeypatch):
    ws = FakeWorksheet()
    monkeypatch.setattr(sheets_server, "get_worksheet", lambda tab, headers: ws)
    with pytest.raises(PermissionError):
        sheets_server.write_findings("Acme", "r1", [], approved_by="")
    res = sheets_server.write_scores("Acme", "r1", [{"dimension": "Talent & skills", "ai_score": None,
                                                     "final_score": 3, "confidence": "Low", "rationale": "x",
                                                     "overridden": True, "override_reason": "known hiring"}], "gc")
    assert res["rows_written"] == 1
    assert ws.rows[0][4] == "" and ws.rows[0][5] == 3 and ws.rows[0][8] == "yes"


# ---------- graph flow with stubbed agents ----------

async def test_graph_pauses_for_approval_then_writes(stub_agents):
    g = graph.build_graph()
    cfg = {"configurable": {"thread_id": "t1"}}
    result = await g.ainvoke({"client": "Acme"}, cfg)
    payload = graph.pending_interrupt(result)
    assert payload and len(payload["scores"]) == 6
    assert stub_agents["research"].count("Governance & risk") == 2  # coordinator re-researched it
    assert stub_agents["written"] is None  # nothing written before approval

    decision = {"action": "approve", "reviewer": "gc",
                "overrides": {"Talent & skills": {"score": 4, "reason": "AI academy known"}}}
    result = await g.ainvoke(Command(resume=decision), cfg)
    assert result["status"] == "saved"
    written = stub_agents["written"]
    assert written["reviewer"] == "gc" and len(written["findings"]) == 6
    talent = next(s for s in written["scores"] if s["dimension"] == "Talent & skills")
    assert talent["ai_score"] == 3 and talent["final_score"] == 4 and talent["overridden"]


async def test_graph_reject_writes_nothing(stub_agents):
    g = graph.build_graph()
    cfg = {"configurable": {"thread_id": "t2"}}
    await g.ainvoke({"client": "Acme"}, cfg)
    result = await g.ainvoke(Command(resume={"action": "reject"}), cfg)
    assert result["status"] == "rejected" and stub_agents["written"] is None
