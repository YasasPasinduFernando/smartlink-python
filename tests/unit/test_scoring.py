"""Connection scoring and idle vs capacity distinction."""

from smartlink.models.enums import ReachabilityState
from smartlink.models.network import NetworkMeasurement
from smartlink.monitoring.quality import score_connection


def test_unlimited_preferred_over_faster_limited():
    unlimited = NetworkMeasurement(
        connection_id="u",
        interface="wlan0",
        download_mbps=12.0,
        latency_ms=30,
        packet_loss_pct=0,
        signal_strength=70,
        reachability=ReachabilityState.OK,
        is_capacity_estimate=True,
    )
    limited = NetworkMeasurement(
        connection_id="l",
        interface="usb0",
        download_mbps=150.0,
        latency_ms=18,
        packet_loss_pct=0,
        signal_strength=95,
        reachability=ReachabilityState.OK,
        is_capacity_estimate=True,
    )
    unlimited_score = score_connection(unlimited, limited=False)
    limited_score = score_connection(limited, limited=True)
    assert unlimited_score > limited_score


def test_stale_and_unreachable_score_poorly():
    stale = NetworkMeasurement(
        connection_id="x",
        interface="wlan0",
        download_mbps=50,
        reachability=ReachabilityState.OK,
        is_stale=True,
        is_capacity_estimate=True,
    )
    down = NetworkMeasurement(
        connection_id="y",
        interface="wlan0",
        download_mbps=0,
        reachability=ReachabilityState.TIMEOUT,
        is_capacity_estimate=True,
    )
    assert score_connection(stale) < 0
    assert score_connection(down) < 0


def test_idle_traffic_not_treated_as_capacity():
    """A measurement without capacity estimate must not invent speed from idle counters."""
    m = NetworkMeasurement(
        connection_id="x",
        interface="wlan0",
        download_mbps=None,
        idle_rx_mbps=40.0,
        reachability=ReachabilityState.OK,
        is_capacity_estimate=False,
        notes="idle is not capacity",
    )
    # score uses download_mbps; None → 0 speed component but still reachable
    score = score_connection(m)
    assert score >= 0
    assert m.download_mbps is None
