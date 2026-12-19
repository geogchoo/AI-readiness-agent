# AI readiness agent

A multi-agent system built with **LangChain, LangGraph and MCP** that assesses a public company's AI
readiness from public signals:

- **Coordinator:** plans search queries per dimension, re-researches dimensions with no evidence, writes the
  headline and next steps, and pauses for **human approval**.
- **Web search agent (Tavily):** gathers cited public evidence for 6 dimensions, running in parallel.
- **RAG scoring agent:** scores each dimension against an internal **AI maturity framework held in a Google Doc**.
- **MCP agent:** after approval, writes findings and scores to a **Google Sheet** through a custom Sheets MCP server.

> Demo project. Scores come from public web signals scored against a mock framework, and are not a
> judgement of any company.

## How it flows

```
plan -> research (6 dimensions in parallel) -> review --(no evidence? retry once)--> research
     -> score (RAG) -> summarize -> APPROVE (human, can override scores) -> write to Google Sheet (MCP)
```

## Structure

```
app.py                          Streamlit UI (run, review, override, approve)
readiness/
  config.py                     settings from .env
  llm.py                        get_llm("coordinator" | "agent")
  schemas.py                    plan, evidence, score, approval data shapes
  agents.py                     the agents: plan, research, score, summarize, write_to_sheet
  graph.py                      LangGraph workflow, routing, human approval (interrupt)
  framework_rag.py              Google Doc -> sections -> Chroma; search_framework tool
  google_clients.py             service account auth, Docs-to-markdown, Sheets helpers
  mcp_servers/sheets_server.py  custom Google Sheets MCP server (2 read tools, 2 approval-gated write tools)
  mcp_servers/client.py         MCP client via langchain-mcp-adapters
  cli.py                        terminal runner
framework/mock_ai_maturity_framework.md   text to paste into the Google Doc (also the offline fallback)
scripts/check_setup.py          health check
tests/                          offline tests, including a full UI run with stubbed agents
```
