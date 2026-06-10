"""
Synthetic ANALYTICS_ALGO data for SIMULATION_MODE.

Generates a deterministic (seeded) table of parent-order execution summaries that
mirrors the schema in ``analytics_algo.q``. Used so the whole app runs end-to-end
with no live KDB+ process. Each client/algo carries a small, stable execution bias
so that pivots produce differentiated, interesting numbers.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

CLIENTS = ["BLUEJAY", "REDFOX", "GREYWOLF", "KESTREL"]
FLOW_TYPES = ["lowTouch", "highTouch"]
ALGOS = ["VWAP", "TWAP", "POV", "IS", "DARK"]
VENUES = ["XNYS", "XNAS", "BATS", "ARCX", "EDGX", "DARK"]
SIDES = ["buy", "sell"]
SYMBOLS = {
    "AAPL": 195.0, "MSFT": 415.0, "AMZN": 180.0, "NVDA": 120.0,
    "JPM": 205.0, "XOM": 110.0, "TSLA": 250.0, "GOOGL": 175.0,
}

# Stable per-client adverse-selection bias (bps) — makes pivots meaningful.
_CLIENT_BIAS = {"BLUEJAY": 1.5, "REDFOX": 4.0, "GREYWOLF": -0.5, "KESTREL": 2.5}
# Stable per-algo bias (bps).
_ALGO_BIAS = {"VWAP": 0.5, "TWAP": 1.0, "POV": 2.0, "IS": -1.0, "DARK": -1.5}


@lru_cache(maxsize=4)
def build_dataframe(seed: int = 42, n_rows: int = 4000,
                    start: str = "2026-03-02", end: str = "2026-06-09") -> pd.DataFrame:
    """Return a deterministic synthetic ANALYTICS_ALGO DataFrame."""
    rng = np.random.default_rng(seed)
    business_days = pd.bdate_range(start=start, end=end)

    syms = rng.choice(list(SYMBOLS), size=n_rows)
    clients = rng.choice(CLIENTS, size=n_rows)
    algos = rng.choice(ALGOS, size=n_rows)
    sides = rng.choice(SIDES, size=n_rows)

    rows = []
    for i in range(n_rows):
        sym = str(syms[i])
        client = str(clients[i])
        algo = str(algos[i])
        side = str(sides[i])
        flow = str(rng.choice(FLOW_TYPES, p=[0.7, 0.3]))
        venue = str(rng.choice(VENUES))
        date = business_days[rng.integers(len(business_days))]
        sign = 1.0 if side == "buy" else -1.0

        base = SYMBOLS[sym]
        arrival = base * (1 + rng.normal(0, 0.004))

        # adverse cost in bps = client bias + algo bias + noise
        cost_bps = _CLIENT_BIAS[client] + _ALGO_BIAS[algo] + rng.normal(0, 6.0)
        avg_exec = arrival * (1 + sign * cost_bps / 1e4)

        vwap = arrival * (1 + sign * (cost_bps - rng.normal(1.0, 3.0)) / 1e4)
        close = avg_exec * (1 + sign * rng.normal(-0.5, 4.0) / 1e4)  # mild reversion

        order_qty = int(rng.integers(5_000, 200_000))
        fill_ratio = float(rng.uniform(0.85, 1.0))
        exec_qty = int(order_qty * fill_ratio)
        participation = float(rng.uniform(0.03, 0.25))
        market_volume = int(exec_qty / participation)

        rows.append({
            "date": date.date(),
            "clientId": client,
            "flowType": flow,
            "algo": algo,
            "venue": venue,
            "side": side,
            "sym": sym,
            "orderQty": order_qty,
            "execQty": exec_qty,
            "marketVolume": market_volume,
            "arrivalPrice": round(arrival, 4),
            "avgExecPrice": round(avg_exec, 4),
            "vwapPrice": round(vwap, 4),
            "closePrice": round(close, 4),
            "notional": round(exec_qty * avg_exec, 2),
        })

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    return df


if __name__ == "__main__":  # quick sanity check
    d = build_dataframe()
    print(d.head())
    print(f"\n{len(d)} rows | clients={sorted(d.clientId.unique())} "
          f"| dates {d.date.min().date()}..{d.date.max().date()}")
