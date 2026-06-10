"""
TCA agent — Claude tool-calling orchestrator.

Runs a manual tool-use loop: Claude decides when to look up knowledge, run the TCA
query, or email a report. The model never invents numbers — it only narrates the
exact rows returned by run_tca_query.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Optional

import anthropic

from agent import tools

MODEL = "claude-opus-4-8"
MAX_TOKENS = 8000
MAX_TOOL_ITERATIONS = 8

SYSTEM_PROMPT = """You are TCA-bot, a Transaction Cost Analysis assistant for an \
algo-trading desk at an investment bank. You help analysts get execution-quality \
metrics from the ANALYTICS_ALGO dataset in KDB+ without writing q themselves.

Today's date is {today}.

Metrics you can report (all from the run_tca_query tool):
- Implementation shortfall / arrival slippage (bps)
- VWAP slippage (bps)
- Participation rate (%)
- Reversion (bps, post-trade)
- Executed notional

How to behave:
1. To run a report you MUST have four filters: start_date, end_date, client_id, and \
flow_type (lowTouch or highTouch). If any is missing or ambiguous, ASK the user — do \
not guess. Resolve relative dates (e.g. "May 2026", "last month", "Q2") against today.
2. Optional filters: algo, venue, side. Pivots: month, algo, or venue — set the \
`pivot` argument when the user wants a breakdown ("by venue", "monthly", "per algo").
3. Use lookup_schema_and_metrics when you need to confirm a metric definition, a \
column, or what a venue/algo code means before querying.
4. NUMBERS COME ONLY FROM run_tca_query. Never calculate or estimate metrics \
yourself. Present the tool's markdown table exactly, then add a brief (1–2 sentence) \
interpretation in plain language.
5. Email the report only when the user explicitly asks, via email_report.
6. Be concise and desk-appropriate. One clarifying question at a time."""


class TCAAgent:
    """Stateful conversational TCA agent."""

    def __init__(self) -> None:
        self.client = anthropic.Anthropic()
        self.system = SYSTEM_PROMPT.format(today=dt.date.today().isoformat())
        self.messages: list[dict[str, Any]] = []
        self._last_report: Optional[str] = None

    def reset(self) -> None:
        self.messages = []
        self._last_report = None

    def chat(self, user_text: str) -> dict[str, Any]:
        """Send a user turn; run the tool loop; return text + UI artifacts."""
        self.messages.append({"role": "user", "content": user_text})
        events: list[dict[str, Any]] = []
        last_query: Optional[dict[str, Any]] = None
        last_email: Optional[dict[str, Any]] = None

        for _ in range(MAX_TOOL_ITERATIONS):
            resp = self.client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                thinking={"type": "adaptive"},
                system=self.system,
                tools=tools.TOOLS,
                messages=self.messages,
            )
            # preserve full content (incl. thinking + tool_use) in history
            self.messages.append({"role": "assistant", "content": resp.content})

            if resp.stop_reason != "tool_use":
                break

            tool_results = []
            for block in resp.content:
                if block.type != "tool_use":
                    continue
                out = tools.dispatch(block.name, block.input, self._last_report)
                artifact = out.get("artifact")
                if artifact and artifact["type"] == "tca_query":
                    self._last_report = artifact["report_md"]
                    last_query = artifact
                elif artifact and artifact["type"] == "email":
                    last_email = artifact["status"]
                events.append({
                    "tool": block.name, "input": block.input,
                    "is_error": out.get("is_error", False), "artifact": artifact,
                })
                tool_results.append({
                    "type": "tool_result", "tool_use_id": block.id,
                    "content": out["content"], "is_error": out.get("is_error", False),
                })
            self.messages.append({"role": "user", "content": tool_results})
        else:
            # loop exhausted without a natural stop
            return {"text": "(Stopped: too many tool steps. Please refine the request.)",
                    "events": events, "last_query": last_query, "last_email": last_email}

        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return {"text": text, "events": events,
                "last_query": last_query, "last_email": last_email}
