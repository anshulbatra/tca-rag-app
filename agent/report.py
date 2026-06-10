"""
Render a TCA query result (from utils.kdb_client.run_tca_query) into a markdown
report. Deterministic — the numbers are formatted here, not by the LLM, so the
report the user sees is exactly what came out of KDB+.
"""

from __future__ import annotations

from typing import Any

_PIVOT_LABEL = {"month": "Month", "algo": "Algo", "venue": "Venue", "none": "Scope"}


def _fmt_notional(v: float) -> str:
    return f"${v:,.0f}"


def format_report(result: dict[str, Any]) -> str:
    """Return a markdown TCA report for a run_tca_query result dict."""
    f = result["filters"]
    pivot = result.get("pivot", "none")
    rows = result.get("rows", [])

    crit = [f"**Client** {f['client_id']}", f"**Flow** {f['flow_type']}",
            f"**Dates** {f['start_date']} → {f['end_date']}"]
    for opt in ("algo", "venue", "side"):
        if f.get(opt):
            crit.append(f"**{opt.capitalize()}** {f[opt]}")
    header = "### TCA Report\n" + " · ".join(crit)
    if pivot != "none":
        header += f"\n_Pivoted by **{pivot}**_"
    if result.get("mode") == "simulation":
        header += "  \n_(simulation mode — synthetic data)_"

    if not rows:
        return header + "\n\n> No matching executions found for these filters."

    label = _PIVOT_LABEL.get(pivot, "Scope")
    head = (f"| {label} | Orders | Exec Notional | IS (bps) | "
            f"VWAP slip (bps) | Reversion (bps) | Participation (%) |")
    sep = "|" + "---|" * 7
    lines = [head, sep]
    for r in rows:
        lines.append(
            f"| {r['group']} | {r['orders']} | {_fmt_notional(r['execNotional'])} "
            f"| {r['isBps']:+.2f} | {r['vwapBps']:+.2f} | {r['reversionBps']:+.2f} "
            f"| {r['participation']:.2f} |"
        )
    return header + "\n\n" + "\n".join(lines)
