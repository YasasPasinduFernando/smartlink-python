"""Connection stability scoring from recent measurements."""

from __future__ import annotations

from statistics import pstdev

from smartlink.models.enums import ReachabilityState
from smartlink.models.network import NetworkMeasurement


def stability_score(
    history: list[NetworkMeasurement],
    *,
    window: int = 5,
) -> float:
    """
    Return 0..100 stability score.

    Penalizes reachability flaps, speed variance, and packet loss.
    """
    samples = [m for m in history if not m.is_stale][-window:]
    if not samples:
        return 0.0

    ok = sum(1 for m in samples if m.reachability == ReachabilityState.OK)
    reach_ratio = ok / len(samples)

    speeds = [m.download_mbps for m in samples if m.download_mbps is not None]
    if len(speeds) >= 2:
        mean = sum(speeds) / len(speeds)
        variance_penalty = min(1.0, (pstdev(speeds) / max(mean, 0.1)))
    else:
        variance_penalty = 0.3 if not speeds else 0.0

    losses = [m.packet_loss_pct for m in samples if m.packet_loss_pct is not None]
    loss_avg = sum(losses) / len(losses) if losses else 0.0
    loss_penalty = min(1.0, loss_avg / 20.0)

    score = 100.0 * reach_ratio * (1.0 - 0.45 * variance_penalty) * (1.0 - 0.35 * loss_penalty)
    return round(max(0.0, min(100.0, score)), 2)
