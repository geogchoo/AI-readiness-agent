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

## Setup (Windows, PowerShell)

### 1. Install and configure

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # once; restart terminal
cd ai-readiness-agent
uv sync
notepad .env
```

Fill in `OPENAI_API_KEY`, `COORDINATOR_MODEL`, `AGENT_MODEL` and `TAVILY_API_KEY` (free key from tavily.com).

### 2. Google setup (service account)

A service account is a robot Google account that the app logs in as. These steps follow the Google Cloud
console as I understand it; menu names may differ slightly.

1. Go to console.cloud.google.com and create a project (e.g. `ai-readiness-agent`).
2. **APIs & Services > Library:** enable **Google Sheets API** and **Google Docs API**.
3. **IAM & Admin > Service Accounts > Create service account.** No roles are needed.
4. Open the service account > **Keys > Add key > Create new key > JSON**. Save the file as
   `credentials/service_account.json`. Never share or commit it.
5. Copy the service account's email address (it looks like `name@project.iam.gserviceaccount.com`).

### 3. Create the Google Doc and Sheet

1. **Framework Doc:** create a Google Doc and paste in `framework/mock_ai_maturity_framework.md`.
   Apply heading styles: the title as **Heading 1**, and each `##` line as **Heading 2**. Keep the six
   dimension names exactly as written. Share the Doc with the service account email as **Viewer**.
2. **Findings Sheet:** create a blank Google Sheet. Share it with the service account email as **Editor**.
   The app creates the `Findings` and `Scores` tabs and their headers on the first save.
3. Put both IDs in `.env`. The ID is the long string in the URL between `/d/` and `/edit`.

### 4. Build the RAG index and check everything

```powershell
uv run python -m readiness.framework_rag      # reads the Google Doc, embeds 8 sections (a fraction of a cent)
uv run python scripts/check_setup.py          # checks keys, Google access, MCP server, index
uv run pytest                                 # 7 offline tests, no API calls
```

Re-run `framework_rag` whenever you edit the Doc.

### 5. Run

```powershell
uv run streamlit run app.py                   # UI with live agent steps, review table and approval
uv run python -m readiness.cli "Pfizer"       # same flow in the terminal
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

## Design choices worth talking about

- **Least-privilege MCP:** the custom Sheets server exposes only 4 tools, not general spreadsheet access.
- **Approval-gated writes:** write tools refuse to run without `approved_by`; the approver's name is saved with every row.
- **No LLM retyping of approved data:** the MCP agent decides the calls, but the approved rows are injected by
  wrapper tools, so the model can't alter them on the way to the sheet.
- **Honest scoring:** no evidence means "insufficient public evidence" with Low confidence, never a guess.
- **Human override with audit trail:** the sheet keeps both `ai_score` and `final_score`, plus the override reason.

## Verify before relying on

Tested here with langgraph 1.3.3, langchain 1.6.0, langchain-mcp-adapters 0.3.2, mcp 1.30.0,
langchain-tavily 0.2.18, gspread 6.2.1 and streamlit 1.68.0. Not yet run against live OpenAI, Tavily or Google APIs.
Check current OpenAI model names, Tavily free-tier limits, and whether your Google Cloud project needs billing
enabled for the Sheets and Docs APIs. My understanding is that it doesn't for this level of use, but verify.
