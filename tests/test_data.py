"""Synthetic ANALYTICS_ALGO data generator."""

import pandas as pd

from data import seed_analytics

EXPECTED_COLS = {
    "date", "clientId", "flowType", "algo", "venue", "side", "sym",
    "orderQty", "execQty", "marketVolume", "arrivalPrice", "avgExecPrice",
    "vwapPrice", "closePrice", "notional",
}


def test_schema_and_size():
    df = seed_analytics.build_dataframe()
    assert EXPECTED_COLS <= set(df.columns)
    assert len(df) == 4000


def test_deterministic():
    a = seed_analytics.build_dataframe(seed=7, n_rows=200)
    b = seed_analytics.build_dataframe(seed=7, n_rows=200)
    pd.testing.assert_frame_equal(a, b)


def test_value_ranges():
    df = seed_analytics.build_dataframe()
    assert set(df["flowType"].unique()) <= {"lowTouch", "highTouch"}
    assert set(df["side"].unique()) <= {"buy", "sell"}
    assert (df["execQty"] <= df["orderQty"]).all()
    assert (df["marketVolume"] >= df["execQty"]).all()
