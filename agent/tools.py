"""
Tool definitions + dispatch for the TCA agent.

Three tools:
  • lookup_schema_and_metrics — semantic retrieval from the knowledge base
  • run_tca_query             — exact aggregation on ANALYTICS_ALGO (KDB+)
  • email_report              — deliver a report (mock SMTP by default)

dispatch() returns a dict: {"content": <str for the model>, "is_error": bool,
"artifact": <optional structured payload for the UI>}.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from agent.report import format_report
from rag.knowledge import get_kb
from utils import emailer, kdb_client

# ── Anthropic tool schemas ────────────────────────────────────────────────────

TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_schema_and_metrics",
        "description": (
            "Search the TCA knowledge base for metric definitions, ANALYTICS_ALGO "
            "column/schema docs, the venue/algo glossary, and example queries. Call "
            "this to ground which columns/metrics a request maps to BEFORE running a "
            "query — e.g. to confirm how 'implementation shortfall' or 'participation "
            "rate' is defined, or what a venue code means."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string",
                          "description": "What to look up, e.g. 'implementation shortfall definition'."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "run_tca_query",
        "description": (
            "Run the TCA aggregation on ANALYTICS_ALGO and return EXACT metrics "
            "(implementation shortfall, VWAP slippage, participation rate, reversion, "
            "executed notional). Only call this once you have the four required "
            "filters. Numbers must come from this tool — never compute or guess them."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Inclusive start date, YYYY-MM-DD."},
                "end_date": {"type": "string", "description": "Inclusive end date, YYYY-MM-DD."},
                "client_id": {"type": "string", "description": "Client identifier, e.g. BLUEJAY."},
                "flow_type": {"type": "string", "enum": ["lowTouch", "highTouch"],
                              "description": "lowTouch (electronic) or highTouch (desk-worked)."},
                "algo": {"type": "string", "description": "Optional algo filter, e.g. VWAP."},
                "venue": {"type": "string", "description": "Optional venue (MIC) filter, e.g. XNYS."},
                "side": {"type": "string", "enum": ["buy", "sell"], "description": "Optional side filter."},
                "pivot": {"type": "string", "enum": ["none", "month", "algo", "venue"],
                          "description": "Break the report down by this dimension. Default none."},
            },
            "required": ["start_date", "end_date", "client_id", "flow_type"],
        },
    },
    {
        "name": "email_report",
        "description": (
            "Email the most recent TCA report to a recipient. Only call this when the "
            "user explicitly asks to email/send the report. If you omit 'body', the "
            "last generated report is used automatically."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "description": "Recipient email address."},
                "subject": {"type": "string", "description": "Optional subject line."},
                "body": {"type": "string", "description": "Optional body; defaults to the last report."},
            },
            "required": ["recipient"],
        },
    },
]

_FLOW_ALIASES = {
    "lowtouch": "lowTouch", "low touch": "lowTouch", "low-touch": "lowTouch",
    "hightouch": "highTouch", "high touch": "highTouch", "high-touch": "highTouch",
}


def _norm_flow(value: str) -> Optional[str]:
    return _FLOW_ALIASES.get(value.strip().lower())


def _valid_date(value: str) -> bool:
    try:
        dt.date.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False


# ── individual tool handlers ──────────────────────────────────────────────────

def _do_lookup(inp: dict[str, Any]) -> dict[str, Any]:
    hits = get_kb().lookup(inp["query"], n_results=4)
    lines = [f"- ({h['kind']}) {h['title']} [score {h['score']}]: {h['text']}" for h in hits]
    return {"content": "Knowledge base results:\n" + "\n".join(lines), "is_error": False}


def _do_query(inp: dict[str, Any]) -> dict[str, Any]:
    missing = [k for k in ("start_date", "end_date", "client_id", "flow_type") if not inp.get(k)]
    if missing:
        return {"is_error": True,
                "content": f"Missing required filters: {', '.join(missing)}. Ask the user for them."}

    for key in ("start_date", "end_date"):
        if not _valid_date(inp[key]):
            return {"is_error": True,
                    "content": f"{key}={inp[key]!r} is not a valid YYYY-MM-DD date."}
    if inp["start_date"] > inp["end_date"]:
        return {"is_error": True, "content": "start_date is after end_date."}

    flow = _norm_flow(inp["flow_type"])
    if flow is None:
        return {"is_error": True,
                "content": f"flow_type={inp['flow_type']!r} invalid; use lowTouch or highTouch."}

    result = kdb_client.run_tca_query(
        start_date=inp["start_date"], end_date=inp["end_date"],
        client_id=inp["client_id"].strip().upper(), flow_type=flow,
        algo=inp.get("algo"), venue=inp.get("venue"), side=inp.get("side"),
        pivot=inp.get("pivot", "none"),
    )
    report_md = format_report(result)
    note = ("\n\nPresent this exact table to the user, then add a 1–2 sentence "
            "interpretation. Do not alter the numbers.")
    return {"content": report_md + note, "is_error": False,
            "artifact": {"type": "tca_query", "result": result, "report_md": report_md}}


def _do_email(inp: dict[str, Any], last_report: Optional[str]) -> dict[str, Any]:
    body = inp.get("body") or last_report
    if not body:
        return {"is_error": True,
                "content": "No report to email yet — run a TCA query first."}
    subject = inp.get("subject") or "Your TCA report"
    status = emailer.send_email(inp["recipient"], subject, body)
    is_err = status.get("status") == "error"
    return {"content": f"Email result: {status}", "is_error": is_err,
            "artifact": {"type": "email", "status": status}}


def dispatch(name: str, tool_input: dict[str, Any],
             last_report: Optional[str] = None) -> dict[str, Any]:
    """Route a tool call to its handler."""
    if name == "lookup_schema_and_metrics":
        return _do_lookup(tool_input)
    if name == "run_tca_query":
        return _do_query(tool_input)
    if name == "email_report":
        return _do_email(tool_input, last_report)
    return {"is_error": True, "content": f"Unknown tool: {name}"}
