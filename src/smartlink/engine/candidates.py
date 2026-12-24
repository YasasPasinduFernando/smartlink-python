"""Single-adapter candidate evaluation without probing inactive SSIDs.

Live HTTP capacity cannot be measured for a disconnected Wi-Fi SSID on one
radio. Candidates are ranked from scan visibility, last known capacity, and
signal. A switch is still required to confirm internet speed (Phase C).
"""

from __future__ import annotations

import time

from smartlink.models.network import ConnectionProfile, NetworkMeasurement
from smartlink.models.settings import SwitchingSettings


def candidate_score(
    profile: ConnectionProfile,
    measurement: NetworkMeasurement | None,
    *,
    min_mbps: float,
) -> float:
    score = 0.0
    if profile.in_range or profile.is_active:
        score += 20.0
    else:
        score -= 40.0
    if profile.signal_strength is not None:
        score += profile.signal_strength / 5.0
    speed = None
    if measurement and measurement.download_mbps is not None and not measurement.is_stale:
        speed = measurement.download_mbps
    elif profile.last_known_mbps is not None:
        speed = profile.last_known_mbps
        score -= 5.0  # historical, not live
    if speed is not None:
        score += min(speed, 40.0)
        if speed >= min_mbps:
            score += 15.0
    # Prefer saved profiles over unsaved scans
    if profile.is_saved:
        score += 8.0
    score -= profile.priority / 50.0
    return score


class CandidateBackoff:
    def __init__(self, seconds: float = 180.0) -> None:
        self.seconds = seconds
        self._until: dict[str, float] = {}

    def mark_failed(self, connection_id: str, now: float | None = None) -> None:
        now = now if now is not None else time.monotonic()
        self._until[connection_id] = now + self.seconds

    def allowed(self, connection_id: str, now: float | None = None) -> bool:
        now = now if now is not None else time.monotonic()
        until = self._until.get(connection_id, 0.0)
        return now >= until


def pick_trial_candidate(
    profiles: list[ConnectionProfile],
    measurements: dict[str, NetworkMeasurement],
    *,
    exclude: set[str],
    settings: SwitchingSettings,
    backoff: CandidateBackoff,
    require_in_range: bool = True,
    limited: bool | None = None,
    skip_known_below_min: bool = False,
    min_known_mbps: float | None = None,
    now: float | None = None,
) -> ConnectionProfile | None:
    ranked: list[tuple[float, ConnectionProfile]] = []
    for p in profiles:
        if p.id in exclude or not p.is_usable:
            continue
        if limited is True and not p.is_limited:
            continue
        if limited is False and p.is_limited:
            continue
        if require_in_range and not (p.in_range or p.is_active):
            continue
        if not backoff.allowed(p.id, now):
            continue
        if skip_known_below_min:
            m = measurements.get(p.id)
            known = None
            if m and m.download_mbps is not None and not m.is_stale:
                known = m.download_mbps
            elif p.last_known_mbps is not None:
                known = p.last_known_mbps
            floor = min_known_mbps if min_known_mbps is not None else settings.min_acceptable_mbps
            if known is not None and known < floor:
                continue
        ranked.append(
            (
                candidate_score(p, measurements.get(p.id), min_mbps=settings.min_acceptable_mbps),
                p,
            )
        )
    if not ranked:
        return None
    ranked.sort(key=lambda x: (-x[0], x[1].priority, x[1].name))
    return ranked[0][1]
