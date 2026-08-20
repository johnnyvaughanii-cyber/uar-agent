import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from expiration_checker import classify

TODAY = date(2026, 6, 1)


def make_item(name, due):
    return {"item": name, "owner": "someone", "due": due}


def test_past_due_date_is_overdue():
    items = [make_item("quarterly review", date(2026, 5, 1))]
    result = classify(items, TODAY, warning_days=45)
    assert result[0]["status"] == "OVERDUE"
    assert result[0]["days_left"] == -31


def test_within_warning_window_is_due_soon():
    items = [make_item("quarterly review", date(2026, 7, 1))]
    result = classify(items, TODAY, warning_days=45)
    assert result[0]["status"] == "DUE SOON"


def test_beyond_warning_window_is_ok():
    items = [make_item("quarterly review", date(2026, 12, 1))]
    result = classify(items, TODAY, warning_days=45)
    assert result[0]["status"] == "OK"


def test_exactly_at_warning_boundary_is_due_soon():
    items = [make_item("quarterly review", date(2026, 7, 16))]
    result = classify(items, TODAY, warning_days=45)
    assert result[0]["status"] == "DUE SOON"


def test_due_today_is_due_soon():
    items = [make_item("quarterly review", TODAY)]
    result = classify(items, TODAY, warning_days=45)
    assert result[0]["status"] == "DUE SOON"


def test_sorted_by_urgency():
    items = [
        make_item("far off", date(2026, 12, 1)),
        make_item("overdue", date(2026, 5, 1)),
        make_item("soon", date(2026, 7, 1)),
    ]
    result = classify(items, TODAY, warning_days=45)
    assert [entry["item"] for entry in result] == ["overdue", "soon", "far off"]