"""TCA aggregation: metric math, pivots, filtering."""

import pandas as pd
import pytest

from utils import kdb_client

FULL_START, FULL_END = "2026-03-02", "2026-06-09"


def test_metric_math_and_weighting():
    """Hand-built rows verify side-signed bps + notional-weighted aggregation."""
    df = pd.DataFrame([
        # IS = +10 bps, notional 100,100
        {"side": "buy", "arrivalPrice": 100.0, "avgExecPrice": 100.10,
         "vwapPrice": 100.0, "closePrice": 100.10, "execQty": 1000,
         "marketVolume": 10000, "notional": 100_100.0},
        # IS = +5 bps, notional 200,100
        {"side": "buy", "arrivalPrice": 200.0, "avgExecPrice": 200.10,
         "vwapPrice": 200.0, "closePrice": 200.10, "execQty": 1000,
         "marketVolume": 10000, "notional": 200_100.0},
    ])
    rows = kdb_client._aggregate(kdb_client._with_metrics(df), None)
    assert len(rows) == 1
    agg = rows[0]
    # (10*100100 + 5*200100) / 300200 ≈ 6.67
    assert agg["isBps"] == pytest.approx(6.67, abs=0.01)
    assert agg["participation"] == pytest.approx(10.0, abs=0.01)
    assert agg["orders"] == 2


def test_total_scope():
    res = kdb_client.run_tca_query(FULL_START, FULL_END, "BLUEJAY", "lowTouch")
    assert res["pivot"] == "none"
    assert res["mode"] == "simulation"
    assert len(res["rows"]) == 1
    assert res["rows"][0]["group"] == "ALL"
    assert res["rows"][0]["orders"] > 0


def test_pivot_by_venue():
    res = kdb_client.run_tca_query(FULL_START, FULL_END, "BLUEJAY", "lowTouch",
                                   pivot="venue")
    groups = {r["group"] for r in res["rows"]}
    assert groups
    assert groups <= {"XNYS", "XNAS", "BATS", "ARCX", "EDGX", "DARK"}


def test_pivot_by_month_keys():
    res = kdb_client.run_tca_query("2026-04-01", "2026-06-09", "REDFOX", "lowTouch",
                                   pivot="month")
    for r in res["rows"]:
        assert r["group"].startswith("2026-")


def test_venue_filter_narrows():
    res = kdb_client.run_tca_query(FULL_START, FULL_END, "BLUEJAY", "lowTouch",
                                   venue="XNYS", pivot="venue")
    assert {r["group"] for r in res["rows"]} <= {"XNYS"}


def test_empty_result():
    res = kdb_client.run_tca_query(FULL_START, FULL_END, "NOSUCHCLIENT", "lowTouch")
    assert res["rows"] == []


def test_invalid_pivot_raises():
    with pytest.raises(ValueError):
        kdb_client.run_tca_query(FULL_START, FULL_END, "BLUEJAY", "lowTouch",
                                 pivot="sector")
