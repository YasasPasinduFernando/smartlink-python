"""Data budget enforcement tests."""

from datetime import date

from smartlink.data.budget import DataBudgetManager
from smartlink.models.settings import DataBudgetSettings


def test_usage_persistence_and_warnings(tmp_db):
    warnings: list[int] = []

    def on_warn(cid, pct, status):
        warnings.append(pct)

    mgr = DataBudgetManager(
        tmp_db,
        DataBudgetSettings(billing_reset_day=1, warn_at_pct=(50, 75, 90, 100)),
        on_warning=on_warn,
    )
    limit = 1_000_000
    day = date(2026, 3, 15)
    tmp_db.add_usage("limited-5g", 600_000, 0, day=day)
    status = mgr.status("limited-5g", limit, hard_limit=True, today=day)
    assert status.used_bytes == 600_000
    assert status.used_pct == 60.0
    assert 50 in warnings
    assert status.blocked is False

    tmp_db.add_usage("limited-5g", 500_000, 0, day=day)
    status = mgr.status("limited-5g", limit, hard_limit=True, today=day)
    assert status.blocked is True
    assert not mgr.allow_use("limited-5g", limit, hard_limit=True, today=day)

    mgr.set_emergency_override(True)
    assert mgr.allow_use("limited-5g", limit, hard_limit=True, today=day)


def test_billing_cycle_reset_day(tmp_db):
    mgr = DataBudgetManager(tmp_db, DataBudgetSettings(billing_reset_day=10))
    start, end = mgr.billing_cycle(date(2026, 3, 5))
    assert start == date(2026, 2, 10)
    assert end == date(2026, 3, 9)
    start, end = mgr.billing_cycle(date(2026, 3, 10))
    assert start == date(2026, 3, 10)


def test_savings_estimate(tmp_db):
    mgr = DataBudgetManager(tmp_db)
    mgr.record_limited_avoided(2_500_000)
    assert mgr.estimated_savings_bytes == 2_500_000
