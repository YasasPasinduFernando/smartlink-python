"""Standby leak and route parsing tests (no live mutations)."""

from smartlink.platform.routing import inspect_standby_leak, parse_default_routes


def test_parse_default_routes():
    text = (
        "default via 192.0.2.1 dev wlan0 proto dhcp metric 600\n"
        "default via 198.51.100.1 dev usb0 metric 100\n"
    )
    routes = parse_default_routes(text, "ipv4")
    assert len(routes) == 2
    assert routes[1].interface == "usb0"
    assert routes[1].metric == 100


def test_leak_when_limited_has_better_metric():
    # Monkeypatch by calling inspect with real system is flaky; unit-test parse + logic via inject
    # Use inspect_standby_leak against live read — may or may not leak; instead test helper path:
    from unittest.mock import patch

    v4 = "default via 1.1.1.1 dev wlan0 metric 600\ndefault via 2.2.2.2 dev usb0 metric 100\n"
    with patch("smartlink.platform.routing._run", side_effect=lambda cmd, timeout=5.0: (
        v4 if "-4" in cmd else "" if "-6" in cmd else ""
    )):
        report = inspect_standby_leak(preferred_interface="wlan0", limited_interface="usb0")
    assert report.leak_risk_ipv4 is True
    assert report.remediation_dry_run


def test_no_leak_when_limited_worse_metric():
    from unittest.mock import patch

    v4 = "default via 1.1.1.1 dev wlan0 metric 100\ndefault via 2.2.2.2 dev usb0 metric 900\n"
    with patch("smartlink.platform.routing._run", side_effect=lambda cmd, timeout=5.0: (
        v4 if "-4" in cmd else ""
    )):
        report = inspect_standby_leak(preferred_interface="wlan0", limited_interface="usb0")
    assert report.leak_risk_ipv4 is False
