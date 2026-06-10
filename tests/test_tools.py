"""Tool dispatch: validation, normalization, query + email routing."""

from agent import tools


def test_missing_required_filter_is_error():
    out = tools.dispatch("run_tca_query", {"start_date": "2026-05-01"})
    assert out["is_error"]
    assert "Missing required" in out["content"]


def test_invalid_date_is_error():
    out = tools.dispatch("run_tca_query", {
        "start_date": "May 1 2026", "end_date": "2026-05-31",
        "client_id": "BLUEJAY", "flow_type": "lowTouch"})
    assert out["is_error"]


def test_start_after_end_is_error():
    out = tools.dispatch("run_tca_query", {
        "start_date": "2026-05-31", "end_date": "2026-05-01",
        "client_id": "BLUEJAY", "flow_type": "lowTouch"})
    assert out["is_error"]


def test_flow_alias_normalized_and_query_runs():
    out = tools.dispatch("run_tca_query", {
        "start_date": "2026-05-01", "end_date": "2026-05-31",
        "client_id": "bluejay", "flow_type": "low touch", "pivot": "venue"})
    assert not out["is_error"]
    art = out["artifact"]
    assert art["type"] == "tca_query"
    assert art["result"]["filters"]["flow_type"] == "lowTouch"
    assert art["result"]["filters"]["client_id"] == "BLUEJAY"
    assert "| Venue |" in art["report_md"]


def test_email_uses_last_report():
    out = tools.dispatch("email_report", {"recipient": "a@b.com"},
                         last_report="### TCA Report\nbody")
    assert not out["is_error"]
    assert out["artifact"]["status"]["status"] == "mocked"


def test_email_without_report_is_error():
    out = tools.dispatch("email_report", {"recipient": "a@b.com"}, last_report=None)
    assert out["is_error"]


def test_unknown_tool():
    assert tools.dispatch("nope", {})["is_error"]
