"""Rules for when capacity probes are allowed.

Critical for single-adapter hosts: never attribute live HTTP capacity to an
SSID that is not the active connection — probes would use the current default
route and invent false speeds for disconnected networks.
"""

from __future__ import annotations

from smartlink.models.enums import ReachabilityState
from smartlink.models.network import ConnectionProfile, NetworkMeasurement


def can_capacity_probe(
    profile: ConnectionProfile,
    *,
    active: ConnectionProfile | None,
    simulation: bool,
    multi_interface: bool,
) -> bool:
    if simulation:
        # Simulation engine has ground-truth per network without using host routing.
        return True
    if active is None or not profile.interface:
        return False
    if profile.id == active.id:
        return True
    # Different L3 interface that is up may be probed (strictly bound via SO_BINDTODEVICE).
    return bool(multi_interface and active.interface and profile.interface != active.interface)


def inactive_placeholder(
    profile: ConnectionProfile,
    *,
    historical: NetworkMeasurement | None = None,
    stale_after: float = 90.0,
) -> NetworkMeasurement:
    """Measurement for a profile that must not be live-probed."""
    if historical is not None:
        historical.mark_stale_if_old(stale_after)
        if not historical.is_stale and historical.is_capacity_estimate:
            historical.notes = (historical.notes + "; ").lstrip("; ")
            historical.notes += "historical sample — not live-probed (inactive on this adapter)"
            return historical
    return NetworkMeasurement(
        connection_id=profile.id,
        interface=profile.interface,
        download_mbps=None,
        upload_mbps=None,
        reachability=ReachabilityState.UNKNOWN,
        is_capacity_estimate=False,
        bytes_consumed_by_test=0,
        notes="inactive on single-adapter path; capacity unknown (not probed via active route)",
    )


def estimate_probe_bytes_per_hour(
    *,
    interval_seconds: float,
    capacity_every_n_cycles: int,
    capacity_sample_max_bytes: int,
    minimize_tests_on_limited: bool,
    active_is_limited: bool,
    capacity_sample_interval_seconds: float = 120.0,
) -> dict[str, float]:
    """Worst-case estimate of monitoring traffic (not a live measurement)."""
    cycles_per_hour = 3600.0 / max(interval_seconds, 0.1)
    # Prefer explicit capacity interval when provided
    capacity_per_hour = 3600.0 / max(capacity_sample_interval_seconds, 1.0)
    capacity_per_hour = min(capacity_per_hour, cycles_per_hour / max(capacity_every_n_cycles, 1))
    if active_is_limited and minimize_tests_on_limited:
        capacity_bytes = 0.0
        captive_bytes = cycles_per_hour * 50  # reachability-only, tiny payloads
        note = "limited+minimize: capacity samples skipped; reachability-only probes"
    else:
        capacity_bytes = capacity_per_hour * capacity_sample_max_bytes
        captive_bytes = capacity_per_hour * 500
        note = (
            "worst-case assumes each capacity sample hits capacity_sample_max_bytes; "
            "real transfers are often smaller"
        )
    hourly = capacity_bytes + captive_bytes
    return {
        "bytes_per_hour": hourly,
        "bytes_per_day": hourly * 24,
        "megabytes_per_hour": hourly / 1_000_000,
        "megabytes_per_day": hourly * 24 / 1_000_000,
        "note": note,
    }
