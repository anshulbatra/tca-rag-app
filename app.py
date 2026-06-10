"""
TCA-RAG-APP — Streamlit chat UI.

A conversational front end over the hybrid text-to-q agent. Ask for TCA metrics in
plain English; the agent collects filters, runs the query on KDB+ (synthetic in
SIMULATION_MODE), renders the report, and can email it.

Run:  uv run streamlit run app.py
"""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from agent.orchestrator import TCAAgent          # noqa: E402
from utils import kdb_client                      # noqa: E402

st.set_page_config(page_title="TCA-RAG-APP", page_icon="📊", layout="wide")

# ── guard: API key ────────────────────────────────────────────────────────────
if not os.getenv("ANTHROPIC_API_KEY"):
    st.error("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.")
    st.stop()

# ── session state ─────────────────────────────────────────────────────────────
if "agent" not in st.session_state:
    st.session_state.agent = TCAAgent()
if "history" not in st.session_state:
    # each entry: {"role": "user"|"assistant", "text": str, "query": artifact|None}
    st.session_state.history = []


def _render_query_artifact(query: dict | None) -> None:
    """Show the structured query result as a dataframe under the assistant turn."""
    if not query:
        return
    rows = query["result"].get("rows", [])
    if not rows:
        return
    df = pd.DataFrame(rows).rename(columns={
        "group": query["result"].get("pivot", "scope"),
        "execNotional": "exec_notional", "isBps": "IS_bps", "vwapBps": "vwap_bps",
        "reversionBps": "reversion_bps", "participation": "participation_%",
    })
    with st.expander("📈 Query result (exact rows from KDB+)", expanded=True):
        st.dataframe(df, use_container_width=True, hide_index=True)


def _submit(message: str) -> None:
    """Send a user message through the agent and append the turn to history."""
    st.session_state.history.append({"role": "user", "text": message, "query": None})
    with st.spinner("Running TCA agent…"):
        result = st.session_state.agent.chat(message)
    st.session_state.history.append(
        {"role": "assistant", "text": result["text"], "query": result.get("last_query")}
    )


# ── sidebar: status + filter helper + email ───────────────────────────────────
with st.sidebar:
    st.header("TCA-RAG-APP")
    mode = "🟡 Simulation (synthetic data)" if kdb_client.SIMULATION_MODE else "🟢 Live KDB+"
    st.caption(f"Data source: {mode}")
    st.divider()

    st.subheader("Quick filters")
    st.caption("Compose a request, or just type in the chat.")
    dims = kdb_client.list_dimension_values()
    client = st.selectbox("Client", dims["clients"])
    flow = st.selectbox("Flow type", ["lowTouch", "highTouch"])
    c1, c2 = st.columns(2)
    start = c1.date_input("Start", value=pd.Timestamp("2026-05-01"))
    end = c2.date_input("End", value=pd.Timestamp("2026-05-31"))
    pivot = st.selectbox("Pivot by", ["none", "month", "algo", "venue"])
    algo = st.selectbox("Algo (optional)", ["(any)"] + dims["algos"])
    venue = st.selectbox("Venue (optional)", ["(any)"] + dims["venues"])

    if st.button("Build request ▶", use_container_width=True):
        parts = [f"Show TCA metrics for client {client}, {flow} flow, "
                 f"from {start.isoformat()} to {end.isoformat()}"]
        if pivot != "none":
            parts.append(f", broken down by {pivot}")
        if algo != "(any)":
            parts.append(f", algo {algo}")
        if venue != "(any)":
            parts.append(f", venue {venue}")
        _submit("".join(parts) + ".")
        st.rerun()

    st.divider()
    st.subheader("Email report")
    recipient = st.text_input("Recipient", placeholder="analyst@bank.com")
    if st.button("Email last report ✉", use_container_width=True):
        if recipient:
            _submit(f"Email the last report to {recipient}.")
            st.rerun()
        else:
            st.warning("Enter a recipient first.")

    if st.button("Reset conversation", use_container_width=True):
        st.session_state.agent.reset()
        st.session_state.history = []
        st.rerun()

# ── main: chat transcript ─────────────────────────────────────────────────────
st.title("📊 TCA Assistant")
st.caption("Conversational Transaction Cost Analysis over KDB+ — hybrid text-to-q RAG.")

if not st.session_state.history:
    st.info("Try: *“Implementation shortfall and participation rate for BLUEJAY, "
            "low touch, May 2026, by venue.”*")

for turn in st.session_state.history:
    with st.chat_message(turn["role"]):
        st.markdown(turn["text"] or "_(no text)_")
        if turn["role"] == "assistant":
            _render_query_artifact(turn.get("query"))

if prompt := st.chat_input("Ask for a TCA report…"):
    _submit(prompt)
    st.rerun()
