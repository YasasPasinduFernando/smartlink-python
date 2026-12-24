"""Stability scoring tests."""

from smartlink.models.enums import ReachabilityState
from smartlink.models.network import NetworkMeasurement
from smartlink.monitoring.stability import stability_score


def _m(speed: float, reach=ReachabilityState.OK, loss: float = 0.0) -> NetworkMeasurement:
    return NetworkMeasurement(
        connection_id="x",
        interface="wlan0",
        download_mbps=speed,
        packet_loss_pct=loss,
        reachability=reach,
        is_capacity_estimate=True,
    )


def test_stable_link_scores_high():
    hist = [_m(18.0) for _ in range(5)]
    assert stability_score(hist) >= 85


def test_flapping_reachability_scores_lower():
    hist = [_m(18.0), _m(18.0, ReachabilityState.TIMEOUT), _m(18.0), _m(0.0, ReachabilityState.TIMEOUT)]
    assert stability_score(hist) < stability_score([_m(18.0)] * 4)
