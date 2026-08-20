import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from access_reconciliation import reconcile


def test_finds_account_with_no_hr_record():
    system = {"alice", "bob", "carol"}
    hr = {"alice", "bob"}
    assert reconcile(system, hr) == {"carol"}


def test_returns_nothing_when_all_accounts_match():
    system = {"alice", "bob"}
    hr = {"alice", "bob"}
    assert reconcile(system, hr) == set()


def test_ignores_employees_with_no_account():
    system = {"alice"}
    hr = {"alice", "bob", "carol"}
    assert reconcile(system, hr) == set()