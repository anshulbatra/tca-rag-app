"""Report formatting + email mock."""

from agent.report import format_report
from utils import emailer


def _result(rows, pivot="venue"):
    return {
        "pivot": pivot, "mode": "simulation",
        "filters": {"start_date": "2026-05-01", "end_date": "2026-05-31",
                    "client_id": "BLUEJAY", "flow_type": "lowTouch",
                    "algo": None, "venue": None, "side": None},
        "rows": rows,
    }


def test_report_has_table_and_rows():
    md = format_report(_result([
        {"group": "XNYS", "orders": 12, "execNotional": 1_234_567.0,
         "isBps": 3.21, "vwapBps": -1.0, "reversionBps": 0.5, "participation": 8.4},
    ]))
    assert "### TCA Report" in md
    assert "| Venue |" in md
    assert "XNYS" in md
    assert "$1,234,567" in md
    assert "+3.21" in md


def test_report_empty():
    md = format_report(_result([]))
    assert "No matching executions" in md


def test_email_mock():
    status = emailer.send_email("analyst@bank.com", "Subj", "Body")
    assert status["status"] == "mocked"
    assert status["recipient"] == "analyst@bank.com"


def test_email_invalid_recipient():
    status = emailer.send_email("not-an-email", "Subj", "Body")
    assert status["status"] == "error"
