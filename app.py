"""Streamlit UI.   Run:  uv run streamlit run app.py

Step 1: enter a public company -> watch the coordinator and agents work (live node updates).
Step 2: review scores, evidence and rationale; override any score with a reason; approve or reject.
Step 3: on approval, the MCP agent writes findings and scores to the Google Sheet.
"""

from __future__ import annotations

import asyncio
import math
import uuid

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from langgraph.types import Command

from readiness import config
from readiness.graph import build_graph

NODE_LABELS = {
    "plan": "Coordinator planned search queries for 6 dimensions",
    "research": "Web search agent gathered public evidence (Tavily)",
    "review": "Coordinator checked for dimensions with no evidence",
    "score": "RAG agent scored each dimension against the maturity framework",
    "summarize": "Coordinator wrote the headline and next steps",
    "write_sheet": "MCP agent saved the results to Google Sheets",
}

st.set_page_config(page_title="AI readiness assessment", page_icon=":bar_chart:", layout="wide")
st.title("Client AI readiness assessment")
st.caption(config.DISCLAIMER)


@st.cache_resource
def get_graph():
    return build_graph()  # one in-memory checkpointer per server process


ss = st.session_state
ss.setdefault("thread_id", None)
ss.setdefault("payload", None)
ss.setdefault("final", None)


async def stream(graph_input, status) -> None:
    cfg = {"configurable": {"thread_id": ss.thread_id}}
    graph = get_graph()
    async for update in graph.astream(graph_input, cfg, stream_mode="updates"):
        for node in update:
            if node in NODE_LABELS:
                status.write(f"✓ {NODE_LABELS[node]}")
    snapshot = graph.get_state(cfg)
    if snapshot.interrupts:
        ss.payload, ss.final = snapshot.interrupts[0].value, None
    else:
        ss.payload, ss.final = None, snapshot.values


def radar(scores: list[dict]) -> go.Figure:
    names = [s["dimension"] for s in scores]
    values = [s["score"] or 0 for s in scores]
    fig = go.Figure(go.Scatterpolar(r=values + values[:1], theta=names + names[:1], fill="toself"))
    fig.update_layout(polar={"radialaxis": {"range": [0, 5], "tickvals": [1, 2, 3, 4, 5]}},
                      showlegend=False, margin={"t": 30, "b": 30}, height=380)
    return fig


def _num(value) -> int | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return int(value)


# ---------- step 1: start ----------

if missing := config.missing_settings():
    st.error(f"Set these in .env first: {', '.join(missing)}")
    st.stop()

with st.form("start"):
    client = st.text_input("Public company to assess", placeholder="e.g. Pfizer")
    started = st.form_submit_button("Run assessment", type="primary")

if started and client.strip():
    ss.thread_id, ss.payload, ss.final = uuid.uuid4().hex, None, None
    with st.status(f"Assessing {client}...", expanded=True) as status:
        asyncio.run(stream({"client": client.strip()}, status))
        status.update(label="Ready for review", state="complete")

# ---------- step 2: review and approve ----------

if ss.payload:
    p = ss.payload
    st.subheader(f"{p['client']}: review before saving")
    st.markdown(f"**{p['summary']['headline']}**")

    left, right = st.columns([1, 1])
    with left:
        st.plotly_chart(radar(p["scores"]), width="stretch")
        st.caption("A score of 0 on the chart means insufficient public evidence.")
    with right:
        st.markdown("**Recommended next steps**")
        for step in p["summary"]["next_steps"]:
            st.markdown(f"- {step}")

    table = pd.DataFrame([{
        "dimension": s["dimension"],
        "ai_score": s["score"],
        "confidence": s["confidence"],
        "sources": len(p["findings"].get(s["dimension"], [])),
        "final_score": s["score"],
        "override_reason": "",
    } for s in p["scores"]])
    edited = st.data_editor(
        table, hide_index=True, width="stretch", key=f"editor_{ss.thread_id}",
        disabled=["dimension", "ai_score", "confidence", "sources"],
        column_config={
            "final_score": st.column_config.NumberColumn("final score (edit to override)", min_value=1, max_value=5, step=1),
            "override_reason": st.column_config.TextColumn("override reason"),
        },
    )

    st.markdown("**Evidence and rationale**")
    for s in p["scores"]:
        label = "insufficient public evidence" if s["score"] is None else f"{s['score']}/5"
        with st.expander(f"{s['dimension']}: {label} ({s['confidence']} confidence)"):
            st.markdown(f"*Rationale:* {s['rationale']}")
            for e in p["findings"].get(s["dimension"], []):
                st.markdown(f"- {e['finding']} ([{e['source_title'] or 'source'}]({e['source_url']}))")

    reviewer = st.text_input("Your name (recorded as approver in the sheet)")
    c1, c2 = st.columns(2)
    approve = c1.button("Approve and save to Google Sheet", type="primary", disabled=not reviewer.strip())
    reject = c2.button("Reject")

    if approve:
        overrides, missing_reason = {}, []
        for row in edited.to_dict("records"):
            ai, final = _num(row["ai_score"]), _num(row["final_score"])
            if final != ai:
                reason = (row.get("override_reason") or "").strip()
                if not reason:
                    missing_reason.append(row["dimension"])
                overrides[row["dimension"]] = {"score": final, "reason": reason}
        if missing_reason:
            st.warning(f"Add an override reason for: {', '.join(missing_reason)}")
        else:
            decision = {"action": "approve", "reviewer": reviewer.strip(), "overrides": overrides}
            with st.status("Saving...", expanded=True) as status:
                asyncio.run(stream(Command(resume=decision), status))
                status.update(label="Done", state="complete")
            st.rerun()
    if reject:
        with st.status("Rejecting...") as status:
            asyncio.run(stream(Command(resume={"action": "reject"}), status))
        st.rerun()

# ---------- step 3: result ----------

if ss.final:
    if ss.final.get("status") == "saved":
        st.success(ss.final.get("write_result", "Saved."))
        if config.sheet_url():
            st.link_button("Open the Google Sheet", config.sheet_url())
    else:
        st.info("Assessment rejected. Nothing was written to the sheet.")
