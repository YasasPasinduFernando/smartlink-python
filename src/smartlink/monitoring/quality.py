"""Lightweight connectivity checks and adaptive capacity sampling.

Important design rules:
- Do not confuse idle interface counters with internet capacity.
- Prefer small probes; full-bandwidth tests are opt-in and capped.
- Mark old measurements stale.
"""

from __future__ import annotations

import logging
import socket
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from smartlink.models.enums import ReachabilityState
from smartlink.models.network import NetworkMeasurement
from smartlink.models.settings import MonitoringSettings
from smartlink.monitoring.sampler import (
    adaptive_capacity_sample,
    check_captive_portal,
    connect_bound_socket,
    validate_interface,
)
from smartlink.monitoring.stability import stability_score
from smartlink.simulation.engine import SimulationEngine

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class IdleCounters:
    rx_bytes: int
    tx_bytes: int
    timestamp: float


def score_connection(
    measurement: NetworkMeasurement,
    *,
    preferred_mbps: float = 20.0,
    min_mbps: float = 7.0,
    limited: bool = False,
) -> float:
    """
    Higher is better. Limited networks are penalized so unlimited is preferred
    even when the limited link is faster.
    """
    if measurement.is_stale:
        return -1.0
    if measurement.reachability not in {ReachabilityState.OK}:
        return -10.0

    speed = measurement.download_mbps or 0.0
    latency = measurement.latency_ms if measurement.latency_ms is not None else 999.0
    loss = measurement.packet_loss_pct if measurement.packet_loss_pct is not None else 100.0
    signal = measurement.signal_strength if measurement.signal_strength is not None else 50

    # Speed component: saturate around preferred target
    speed_score = min(speed / preferred_mbps, 1.5) * 50.0
    if speed < min_mbps:
        speed_score *= 0.35

    latency_score = max(0.0, 20.0 - (latency / 10.0))
    loss_score = max(0.0, 15.0 - loss)
    signal_score = (signal / 100.0) * 15.0

    total = speed_score + latency_score + loss_score + signal_score
    if limited:
        total *= 0.45  # strong preference for unlimited when usable
    return round(total, 3)


class QualityMonitor:
    """Collects reachability + optional capacity samples per connection."""

    def __init__(
        self,
        settings: MonitoringSettings | None = None,
        *,
        simulation: SimulationEngine | None = None,
    ) -> None:
        self.settings = settings or MonitoringSettings()
        self.simulation = simulation
        self._history: dict[str, deque[NetworkMeasurement]] = defaultdict(
            lambda: deque(maxlen=64)
        )
        self._idle: dict[str, IdleCounters] = {}
        self._bytes_used_by_tests: int = 0

    @property
    def test_bytes_consumed(self) -> int:
        return self._bytes_used_by_tests

    def history(self, connection_id: str) -> list[NetworkMeasurement]:
        return list(self._history[connection_id])

    def latest(self, connection_id: str) -> NetworkMeasurement | None:
        hist = self._history[connection_id]
        return hist[-1] if hist else None

    def record(self, measurement: NetworkMeasurement) -> NetworkMeasurement:
        measurement.mark_stale_if_old(self.settings.measurement_stale_after_seconds)
        self._history[measurement.connection_id].append(measurement)
        self._bytes_used_by_tests += measurement.bytes_consumed_by_test
        return measurement

    def probe_reachability(
        self,
        connection_id: str,
        interface: str | None = None,
        host: str = "1.1.1.1",
        port: int = 443,
        timeout: float = 2.0,
    ) -> NetworkMeasurement:
        """Lightweight TCP connect check — not a speed test."""
        if self.simulation is not None:
            m = self.simulation.measure(connection_id)
            # Strip capacity numbers for pure reachability probes in sim when desired
            return self.record(
                NetworkMeasurement(
                    connection_id=connection_id,
                    interface=interface or m.interface,
                    latency_ms=m.latency_ms,
                    reachability=m.reachability,
                    signal_strength=m.signal_strength,
                    is_capacity_estimate=False,
                    bytes_consumed_by_test=0,
                    download_mbps=None,
                    upload_mbps=None,
                )
            )

        start = time.perf_counter()
        reachability = ReachabilityState.UNKNOWN
        latency_ms = None
        note = "reachability probe (idle traffic is not capacity)"
        if interface is not None:
            ok, reason = validate_interface(interface)
            if not ok:
                return self.record(
                    NetworkMeasurement(
                        connection_id=connection_id,
                        interface=interface,
                        latency_ms=None,
                        reachability=ReachabilityState.NO_ROUTE,
                        is_capacity_estimate=False,
                        bytes_consumed_by_test=0,
                        notes=reason,
                    )
                )
        try:
            sock = connect_bound_socket(host, port, interface=interface, timeout=timeout)
            latency_ms = (time.perf_counter() - start) * 1000.0
            reachability = ReachabilityState.OK
            sock.close()
        except TimeoutError:
            reachability = ReachabilityState.TIMEOUT
            note = "reachability probe timed out"
        except socket.gaierror as exc:
            reachability = ReachabilityState.DNS_FAILURE
            note = f"DNS failure: {exc}"
        except OSError as exc:
            msg = str(exc).lower()
            if "name or service" in msg or "dns" in msg:
                reachability = ReachabilityState.DNS_FAILURE
            else:
                reachability = ReachabilityState.NO_ROUTE
            note = str(exc)
            logger.debug("Reachability probe failed on %s: %s", interface, exc)

        return self.record(
            NetworkMeasurement(
                connection_id=connection_id,
                interface=interface,
                latency_ms=latency_ms,
                reachability=reachability,
                is_capacity_estimate=False,
                bytes_consumed_by_test=0,
                notes=note,
            )
        )

    def sample_capacity(
        self,
        connection_id: str,
        interface: str | None = None,
        *,
        limited: bool = False,
    ) -> NetworkMeasurement:
        """Adaptive throughput sample — uses simulation when provided."""
        if limited and self.settings.minimize_tests_on_limited:
            # On limited links, prefer reachability-only unless explicitly forced.
            m = self.probe_reachability(connection_id, interface)
            m.notes = "capacity sample skipped on limited link"
            return m

        if self.simulation is not None:
            return self.record(self.simulation.measure(connection_id))

        # Refuse live unbound capacity probes — always require a valid interface.
        if not interface:
            return self.record(
                NetworkMeasurement(
                    connection_id=connection_id,
                    interface=interface,
                    reachability=ReachabilityState.NO_ROUTE,
                    is_capacity_estimate=False,
                    bytes_consumed_by_test=0,
                    notes="no network interface assigned; refusing unbound capacity probe",
                )
            )
        ok, reason = validate_interface(interface)
        if not ok:
            return self.record(
                NetworkMeasurement(
                    connection_id=connection_id,
                    interface=interface,
                    reachability=ReachabilityState.NO_ROUTE,
                    is_capacity_estimate=False,
                    bytes_consumed_by_test=0,
                    notes=reason,
                )
            )

        # Captive portal check first (cheap, strictly bound); skip capacity unless OK.
        captive = check_captive_portal(interface=interface)
        idle_rx, idle_tx = self._idle_rates(interface)
        if captive != ReachabilityState.OK:
            detail = (
                "captive portal detected; capacity sample skipped"
                if captive == ReachabilityState.CAPTIVE_PORTAL
                else f"captive/reachability check failed ({captive.value}); capacity sample skipped"
            )
            return self.record(
                NetworkMeasurement(
                    connection_id=connection_id,
                    interface=interface,
                    reachability=captive,
                    idle_rx_mbps=idle_rx,
                    idle_tx_mbps=idle_tx,
                    is_capacity_estimate=False,
                    bytes_consumed_by_test=0,
                    notes=detail,
                )
            )

        sample = adaptive_capacity_sample(
            max_bytes=self.settings.capacity_sample_max_bytes,
            confirm_bytes=getattr(self.settings, "capacity_confirm_bytes", 384_000),
            interface=interface,
            limited=limited,
            min_mbps=7.0,
            recovery_mbps=10.0,
        )
        return self.record(
            NetworkMeasurement(
                connection_id=connection_id,
                interface=interface,
                download_mbps=sample.download_mbps,
                latency_ms=sample.latency_ms,
                reachability=sample.reachability,
                idle_rx_mbps=idle_rx,
                idle_tx_mbps=idle_tx,
                is_capacity_estimate=sample.download_mbps is not None,
                bytes_consumed_by_test=sample.bytes_consumed,
                notes=sample.notes
                + "; idle traffic is not treated as internet capacity",
            )
        )

    def stability(self, connection_id: str, window: int = 5) -> float:
        return stability_score(self.history(connection_id), window=window)

    def consecutive_below(
        self,
        connection_id: str,
        threshold_mbps: float,
        count: int,
    ) -> bool:
        hist = [
            m
            for m in self._history[connection_id]
            if m.is_capacity_estimate and m.download_mbps is not None and not m.is_stale
        ]
        if len(hist) < count:
            return False
        return all((m.download_mbps or 0.0) < threshold_mbps for m in hist[-count:])

    def consecutive_above(
        self,
        connection_id: str,
        threshold_mbps: float,
        count: int,
    ) -> bool:
        hist = [
            m
            for m in self._history[connection_id]
            if m.is_capacity_estimate and m.download_mbps is not None and not m.is_stale
        ]
        if len(hist) < count:
            return False
        return all((m.download_mbps or 0.0) >= threshold_mbps for m in hist[-count:])

    def _idle_rates(self, interface: str) -> tuple[float, float]:
        """Return recent idle rx/tx Mbps from /sys counters — NOT internet capacity."""
        rx_path = f"/sys/class/net/{interface}/statistics/rx_bytes"
        tx_path = f"/sys/class/net/{interface}/statistics/tx_bytes"
        try:
            with open(rx_path, encoding="utf-8") as rf, open(tx_path, encoding="utf-8") as tf:
                rx = int(rf.read().strip())
                tx = int(tf.read().strip())
        except OSError:
            return 0.0, 0.0
        now = time.time()
        prev = self._idle.get(interface)
        self._idle[interface] = IdleCounters(rx, tx, now)
        if not prev:
            return 0.0, 0.0
        dt = max(now - prev.timestamp, 1e-6)
        rx_mbps = ((rx - prev.rx_bytes) * 8) / dt / 1_000_000
        tx_mbps = ((tx - prev.tx_bytes) * 8) / dt / 1_000_000
        return max(0.0, rx_mbps), max(0.0, tx_mbps)
