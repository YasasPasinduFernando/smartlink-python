"""Database persistence tests."""

from datetime import date

from smartlink.models.settings import AppSettings


def test_settings_roundtrip(tmp_db):
    s = AppSettings()
    s.switching.min_acceptable_mbps = 9.5
    s.theme = "light"
    tmp_db.save_settings(s)
    loaded = tmp_db.load_settings()
    assert loaded.switching.min_acceptable_mbps == 9.5
    assert loaded.theme == "light"


def test_connection_meta_and_events(tmp_db):
    tmp_db.upsert_connection_meta(
        {
            "connection_id": "limited-5g",
            "name": "Limited 5G",
            "category": "limited",
            "priority": 90,
            "monthly_data_limit_bytes": 10_000_000,
            "hard_limit": True,
        }
    )
    meta = tmp_db.list_connection_meta()
    assert meta[0]["category"] == "limited"
    assert meta[0]["hard_limit"] is True

    tmp_db.add_switch_event(
        {
            "from_connection_id": "a",
            "to_connection_id": "b",
            "reason": "low_speed",
            "success": True,
            "rolled_back": False,
            "dry_run": True,
            "detail": "test",
        }
    )
    events = tmp_db.list_switch_events()
    assert len(events) == 1
    assert events[0]["reason"] == "low_speed"


def test_usage_survives_reconnect(tmp_db):
    tmp_db.add_usage("limited-5g", 100, 50, day=date(2026, 1, 2))
    tmp_db.add_usage("limited-5g", 20, 5, day=date(2026, 1, 2))
    rx, tx = tmp_db.usage_for_day("limited-5g", date(2026, 1, 2))
    assert rx == 120
    assert tx == 55
