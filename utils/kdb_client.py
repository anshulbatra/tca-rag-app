"""
KDB+/q client for the ANALYTICS_ALGO table.

Live mode  : connects to a running KDB+ process via PyKX and calls the `runTCA`
             function defined in data/analytics_algo.q.
Simulation : replicates `runTCA` over synthetic data (data/seed_analytics.py) so
             the app runs with no q license / no live process. SIMULATION_MODE is
             the default; flip SIMULATION_MODE=false to use the live path.

Both paths return the SAME shape:
    {
      "pivot":   "venue" | "month" | "algo" | "none",
      "filters": {...},
      "rows":    [ {<group>, "orders", "execNotional", "isBps",
                    "vwapBps", "reversionBps", "participation"}, ... ],
    }
bps metrics are notional-weighted; participation is Σexec / ΣmarketVolume × 100.
"""

from __future__ import annotations

import os
from typing import Any, Optional

import pandas as pd

from data import seed_analytics

SIMULATION_MODE = os.getenv("SIMULATION_MODE", "true").lower() == "true"
KDB_HOST = os.getenv("KDB_HOST", "localhost")
KDB_PORT = int(os.getenv("KDB_PORT", "5010"))

VALID_PIVOTS = {"month", "algo", "venue", "none"}
_PIVOT_COL = {"month": "month", "algo": "algo", "venue": "venue"}

# ── optional pykx import ──────────────────────────────────────────────────────
try:
    import pykx as kx  # type: ignore
    _PYKX_AVAILABLE = True
except ImportError:
    kx = None  # type: ignore
    _PYKX_AVAILABLE = False


def _live() -> bool:
    return _PYKX_AVAILABLE and not SIMULATION_MODE


# ── metric computation (shared definition of the q logic) ─────────────────────

def _with_metrics(df: pd.DataFrame) -> pd.DataFrame:
    sign = df["side"].map({"buy": 1.0, "sell": -1.0})
    out = df.copy()
    out["isBps"] = sign * 1e4 * (df["avgExecPrice"] - df["arrivalPrice"]) / df["arrivalPrice"]
    out["vwapBps"] = sign * 1e4 * (df["avgExecPrice"] - df["vwapPrice"]) / df["vwapPrice"]
    out["reversionBps"] = sign * 1e4 * (df["closePrice"] - df["avgExecPrice"]) / df["avgExecPrice"]
    return out


def _aggregate(df: pd.DataFrame, group_col: Optional[str]) -> list[dict[str, Any]]:
    """Notional-weighted aggregation, optionally grouped by *group_col*."""
    def agg_one(g: pd.DataFrame) -> dict[str, Any]:
        notional = g["notional"].sum()
        wt = (lambda col: float((g[col] * g["notional"]).sum() / notional)
              if notional else 0.0)
        return {
            "orders": int(len(g)),
            "execNotional": round(float(notional), 2),
            "isBps": round(wt("isBps"), 2),
            "vwapBps": round(wt("vwapBps"), 2),
            "reversionBps": round(wt("reversionBps"), 2),
            "participation": round(
                100 * float(g["execQty"].sum()) / float(g["marketVolume"].sum()), 2
            ),
        }

    if group_col is None:
        return [{"group": "ALL", **agg_one(df)}]

    rows = []
    for key, g in df.groupby(group_col, sort=True):
        rows.append({"group": str(key), **agg_one(g)})
    return rows


# ── simulation query path ─────────────────────────────────────────────────────

def _run_sim(start_date: str, end_date: str, client_id: str, flow_type: str,
             algo: Optional[str], venue: Optional[str], side: Optional[str],
             pivot: str) -> list[dict[str, Any]]:
    df = seed_analytics.build_dataframe()
    start, end = pd.Timestamp(start_date), pd.Timestamp(end_date)

    mask = (
        (df["date"] >= start) & (df["date"] <= end)
        & (df["clientId"] == client_id) & (df["flowType"] == flow_type)
    )
    if algo:
        mask &= df["algo"] == algo
    if venue:
        mask &= df["venue"] == venue
    if side:
        mask &= df["side"] == side
    df = df.loc[mask]

    if df.empty:
        return []

    df = _with_metrics(df)
    if pivot == "month":
        df = df.assign(month=df["date"].dt.to_period("M").astype(str))
    group_col = _PIVOT_COL.get(pivot)  # None for "none"
    return _aggregate(df, group_col)


# ── live query path ───────────────────────────────────────────────────────────

def _qsym(value: Optional[str]) -> str:
    """Render a q symbol literal, or the null symbol ` for None."""
    return f"`{value}" if value else "`"


def _run_live(start_date: str, end_date: str, client_id: str, flow_type: str,
              algo: Optional[str], venue: Optional[str], side: Optional[str],
              pivot: str) -> list[dict[str, Any]]:
    conn = kx.QConnection(host=KDB_HOST, port=KDB_PORT)
    try:
        by_col = _PIVOT_COL.get(pivot) or ""
        call = (
            f"runTCA[{start_date.replace('-', '.')}; {end_date.replace('-', '.')}; "
            f"`{client_id}; `{flow_type}; {_qsym(algo)}; {_qsym(venue)}; "
            f"{_qsym(side)}; {_qsym(by_col) if by_col else '`'}]"
        )
        result = conn(call)
        records = result.pd().to_dict(orient="records")
    finally:
        conn.close()

    # normalise to the shared shape
    out = []
    for r in records:
        group = r.get(by_col, "ALL") if by_col else "ALL"
        out.append({
            "group": str(group),
            "orders": int(r.get("orders", 0)),
            "execNotional": round(float(r.get("execNotional", 0)), 2),
            "isBps": round(float(r.get("isBps", 0)), 2),
            "vwapBps": round(float(r.get("vwapBps", 0)), 2),
            "reversionBps": round(float(r.get("reversionBps", 0)), 2),
            "participation": round(float(r.get("participation", 0)), 2),
        })
    return out


# ── public API ────────────────────────────────────────────────────────────────

def run_tca_query(start_date: str, end_date: str, client_id: str, flow_type: str,
                  algo: Optional[str] = None, venue: Optional[str] = None,
                  side: Optional[str] = None, pivot: str = "none") -> dict[str, Any]:
    """Run the TCA aggregation and return rows in the shared shape."""
    pivot = (pivot or "none").lower()
    if pivot not in VALID_PIVOTS:
        raise ValueError(f"pivot must be one of {sorted(VALID_PIVOTS)}, got {pivot!r}")

    runner = _run_live if _live() else _run_sim
    rows = runner(start_date, end_date, client_id, flow_type, algo, venue, side, pivot)
    return {
        "pivot": pivot,
        "filters": {
            "start_date": start_date, "end_date": end_date, "client_id": client_id,
            "flow_type": flow_type, "algo": algo, "venue": venue, "side": side,
        },
        "rows": rows,
        "mode": "live" if _live() else "simulation",
    }


def list_dimension_values() -> dict[str, list[str]]:
    """Distinct filter values, for UI dropdowns. Synthetic in simulation mode."""
    if _live():
        conn = kx.QConnection(host=KDB_HOST, port=KDB_PORT)
        try:
            def distinct(col: str) -> list[str]:
                return [str(x) for x in conn(f"distinct ANALYTICS_ALGO`{col}").py()]
            return {
                "clients": sorted(distinct("clientId")),
                "flowTypes": sorted(distinct("flowType")),
                "algos": sorted(distinct("algo")),
                "venues": sorted(distinct("venue")),
            }
        finally:
            conn.close()

    df = seed_analytics.build_dataframe()
    return {
        "clients": sorted(df["clientId"].unique().tolist()),
        "flowTypes": sorted(df["flowType"].unique().tolist()),
        "algos": sorted(df["algo"].unique().tolist()),
        "venues": sorted(df["venue"].unique().tolist()),
    }


def check_connection() -> bool:
    """True if the data source is reachable (always True in simulation mode)."""
    if _live():
        try:
            conn = kx.QConnection(host=KDB_HOST, port=KDB_PORT, timeout=3)
            conn("1+1")
            conn.close()
            return True
        except Exception:
            return False
    return True
