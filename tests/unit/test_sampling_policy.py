"""Single-adapter capacity probe guardrails."""

from smartlink.models.enums import ConnectionCategory, DeviceType, ReachabilityState
from smartlink.models.network import ConnectionProfile
from smartlink.monitoring.policy import (
    can_capacity_probe,
    estimate_probe_bytes_per_hour,
    inactive_placeholder,
)


def test_inactive_ssid_not_probed_on_single_adapter():
    active = ConnectionProfile(
        id="a", name="A", category=ConnectionCategory.UNLIMITED, is_active=True, interface="wlan0"
    )
    other = ConnectionProfile(
        id="b", name="B", category=ConnectionCategory.UNLIMITED, is_active=False, interface="wlan0"
    )
    assert can_capacity_probe(active, active=active, simulation=False, multi_interface=False)
    assert not can_capacity_probe(other, active=active, simulation=False, multi_interface=False)


def test_simulation_may_probe_all():
    active = ConnectionProfile(id="a", name="A", is_active=True, interface="wlan0")
    other = ConnectionProfile(id="b", name="B", is_active=False, interface="wlan0")
    assert can_capacity_probe(other, active=active, simulation=True, multi_interface=False)


def test_multi_interface_allows_other_nic():
    active = ConnectionProfile(id="a", name="A", is_active=True, interface="wlan0")
    usb = ConnectionProfile(
        id="u",
        name="5G",
        category=ConnectionCategory.LIMITED,
        is_active=False,
        interface="usb0",
        device_type=DeviceType.USB_TETHER,
    )
    assert can_capacity_probe(usb, active=active, simulation=False, multi_interface=True)


def test_inactive_placeholder_has_no_fake_capacity():
    p = ConnectionProfile(id="x", name="X", interface="wlan0")
    m = inactive_placeholder(p)
    assert m.download_mbps is None
    assert m.is_capacity_estimate is False
    assert m.reachability == ReachabilityState.UNKNOWN


def test_probe_budget_estimate_minimizes_limited():
    unlimited = estimate_probe_bytes_per_hour(
        interval_seconds=20,
        capacity_every_n_cycles=6,
        capacity_sample_max_bytes=128_000,
        minimize_tests_on_limited=True,
        active_is_limited=False,
        capacity_sample_interval_seconds=120,
    )
    limited = estimate_probe_bytes_per_hour(
        interval_seconds=20,
        capacity_every_n_cycles=6,
        capacity_sample_max_bytes=128_000,
        minimize_tests_on_limited=True,
        active_is_limited=True,
        capacity_sample_interval_seconds=120,
    )
    assert unlimited["bytes_per_day"] > limited["bytes_per_day"]
    assert limited["megabytes_per_day"] < 1.0
    # Worst-case unlimited ceiling with defaults should stay well under 100 MB/day
    assert unlimited["megabytes_per_day"] < 100.0
