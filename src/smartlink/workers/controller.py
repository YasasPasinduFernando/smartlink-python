"""Headless application controller coordinating monitoring and switching."""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from smartlink.config import (
    ENV_DRY_RUN,
    ENV_SIMULATION,
    USAGE_COUNTERS_PATH,
    env_flag,
    resolve_db_path,
)
from smartlink.data.budget import DataBudgetManager
from smartlink.data.usage_tracker import UsageTracker
from smartlink.db.store import Database
from smartlink.engine.switcher import SwitchingEngine
from smartlink.hardware.discovery import HardwareDetector
from smartlink.models.enums import ReachabilityState
from smartlink.models.network import NetworkMeasurement, NetworkStatus
from smartlink.models.settings import AppSettings
from smartlink.monitoring.policy import (
    can_capacity_probe,
    estimate_probe_bytes_per_hour,
    inactive_placeholder,
)
from smartlink.monitoring.quality import QualityMonitor
from smartlink.network.manager import NetworkManagerService, create_backend
from smartlink.notifications.notify import NotificationService
from smartlink.platform.routing import inspect_standby_leak, vpn_owns_default_route
from smartlink.simulation.engine import SimulationEngine, demo_scenario
from smartlink.workers.ipc import DaemonStatus, write_status

logger = logging.getLogger(__name__)


@dataclass
class ControllerState:
    status: NetworkStatus = field(default_factory=NetworkStatus)
    last_decision: str = ""
    running: bool = False


class SmartLinkController:
    """Owns backend services and an optional background monitor loop."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        db: Database | None = None,
        simulation_engine: SimulationEngine | None = None,
        write_ipc_status: bool = False,
    ) -> None:
        self.settings = settings or AppSettings()
        if env_flag(ENV_SIMULATION):
            self.settings.simulation_mode = True
        if env_flag(ENV_DRY_RUN, default=self.settings.dry_run):
            self.settings.dry_run = True

        self.db = db or Database(resolve_db_path())
        stored = self.db.load_settings()
        if settings is None:
            self.settings = stored

        self.simulation = simulation_engine
        if self.settings.simulation_mode and self.simulation is None:
            self.simulation = demo_scenario()

        backend = create_backend(
            simulation=self.settings.simulation_mode,
            dry_run=self.settings.dry_run and not self.settings.simulation_mode,
            simulation_engine=self.simulation,
        )
        if self.settings.simulation_mode:
            from smartlink.network.manager import SimulationBackend

            backend = SimulationBackend(self.simulation)  # type: ignore[arg-type]

        self.network = NetworkManagerService(backend)
        self.monitor = QualityMonitor(
            self.settings.monitoring,
            simulation=self.simulation,
        )
        self.engine = SwitchingEngine(self.network, self.monitor, self.settings.switching)
        self.notifier = NotificationService(enabled=self.settings.notifications_enabled)
        self.budget = DataBudgetManager(
            self.db,
            self.settings.data_budget,
            on_warning=self._on_budget_warning,
        )
        self.usage_tracker = UsageTracker(USAGE_COUNTERS_PATH)
        self.hardware = HardwareDetector()
        self.write_ipc_status = write_ipc_status
        self._last_rx_mbps = 0.0
        self._last_tx_mbps = 0.0
        self._leak_warning = ""
        self._vpn_active = False
        self._last_prune_tick = 0
        self._last_capacity_at = 0.0

        self.state = ControllerState()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._listeners: list[Callable[[NetworkStatus], None]] = []
        self._tick = 0
        self._lock = threading.RLock()

    def add_listener(self, cb: Callable[[NetworkStatus], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[NetworkStatus], None]) -> None:
        with contextlib.suppress(ValueError):
            self._listeners.remove(cb)

    def _emit(self) -> None:
        for cb in list(self._listeners):
            try:
                cb(self.state.status)
            except Exception as exc:  # noqa: BLE001
                logger.debug("listener error: %s", exc)

    def _on_budget_warning(self, connection_id: str, pct: int, status: Any) -> None:
        self.notifier.notify(
            "SmartLink data warning",
            f"{connection_id} reached {pct}% of local data budget "
            f"({status.used_bytes} / {status.limit_bytes} bytes). "
            "Local estimate — not ISP billing.",
        )

    def _historical_measurement(self, connection_id: str) -> NetworkMeasurement | None:
        row = self.db.latest_capacity_measurement(connection_id)
        if not row:
            return None
        try:
            ts = datetime.fromisoformat(row["recorded_at"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            ts = datetime.now(UTC)
        return NetworkMeasurement(
            connection_id=connection_id,
            interface=row.get("interface"),
            download_mbps=row.get("download_mbps"),
            upload_mbps=row.get("upload_mbps"),
            latency_ms=row.get("latency_ms"),
            packet_loss_pct=row.get("packet_loss_pct"),
            jitter_ms=row.get("jitter_ms"),
            signal_strength=row.get("signal_strength"),
            reachability=ReachabilityState(row["reachability"])
            if row.get("reachability")
            else ReachabilityState.UNKNOWN,
            bytes_consumed_by_test=0,
            is_capacity_estimate=True,
            timestamp=ts,
        )

    def _multi_interface(self, adapters: list) -> bool:
        managed = [
            a
            for a in adapters
            if getattr(a, "is_managed_candidate", False) and getattr(a, "is_up", False)
        ]
        # Distinct UP non-wifi-p2p interfaces that can carry IP
        names = {a.name for a in managed}
        return len(names) >= 2

    def refresh_status(self) -> NetworkStatus:
        with self._lock:
            active = self.network.get_active()
            adapters = self.network.list_adapters()
            available = self.network.list_connections()
            latest = self.monitor.latest(active.id) if active else None
            stability = (
                self.monitor.stability(active.id, self.settings.switching.stability_window)
                if active
                else None
            )
            remaining = None
            if active and active.is_limited and active.monthly_data_limit_bytes:
                remaining = self.budget.status(
                    active.id, active.monthly_data_limit_bytes, hard_limit=active.hard_limit
                ).remaining_bytes
            estimate = estimate_probe_bytes_per_hour(
                interval_seconds=self.settings.monitoring.interval_seconds,
                capacity_every_n_cycles=self.settings.monitoring.capacity_every_n_cycles,
                capacity_sample_max_bytes=self.settings.monitoring.capacity_sample_max_bytes,
                minimize_tests_on_limited=self.settings.monitoring.minimize_tests_on_limited,
                active_is_limited=bool(active and active.is_limited),
                capacity_sample_interval_seconds=self.settings.monitoring.capacity_sample_interval_seconds,
            )
            single = not self.hardware.supports_simultaneous_wifi(adapters)
            status = NetworkStatus(
                active_connection=active,
                adapters=adapters,
                available=available,
                latest_measurement=latest,
                auto_switch_enabled=self.engine.auto_enabled,
                auto_switch_paused=self.engine.paused,
                locked_connection_id=self.engine.locked_connection_id,
                dry_run=self.settings.dry_run,
                simulation=self.settings.simulation_mode,
                message=self.state.last_decision,
                instantaneous_rx_mbps=self._last_rx_mbps,
                instantaneous_tx_mbps=self._last_tx_mbps,
                stability=stability,
                remaining_budget_bytes=remaining,
                leak_warning=self._leak_warning,
                vpn_active=self._vpn_active,
                single_adapter=single,
                probe_bytes_estimate_per_day=estimate["bytes_per_day"],
            )
            self.state.status = status
            if self.write_ipc_status:
                write_status(
                    DaemonStatus(
                        active_name=active.name if active else None,
                        active_id=active.id if active else None,
                        decision=status.message,
                        simulation=status.simulation,
                        dry_run=status.dry_run,
                        auto_paused=status.auto_switch_paused,
                        instantaneous_rx_mbps=status.instantaneous_rx_mbps,
                        instantaneous_tx_mbps=status.instantaneous_tx_mbps,
                        capacity_mbps=latest.download_mbps if latest else None,
                        remaining_budget_bytes=remaining,
                        leak_warning=self._leak_warning,
                        vpn_active=self._vpn_active,
                        test_bytes_consumed=self.monitor.test_bytes_consumed,
                    )
                )
            self._emit()
            return status

    def monitor_once(self) -> NetworkStatus:
        """Run one monitoring + decision cycle."""
        with self._lock:
            self._tick += 1
            if self.simulation is not None:
                self.simulation.tick(1)

            profiles = self.network.list_connections()
            meta = {m["connection_id"]: m for m in self.db.list_connection_meta()}
            for p in profiles:
                hist = self._historical_measurement(p.id)
                if hist and hist.download_mbps is not None:
                    p.last_known_mbps = hist.download_mbps
                if p.id in meta:
                    from smartlink.models.enums import ConnectionCategory

                    m = meta[p.id]
                    with contextlib.suppress(ValueError):
                        p.category = ConnectionCategory(m["category"])
                    p.priority = int(m["priority"])
                    p.auto_switch_enabled = bool(m["auto_switch_enabled"])
                    p.monthly_data_limit_bytes = m.get("monthly_data_limit_bytes")
                    p.hard_limit = bool(m.get("hard_limit"))
            self.engine.backoff.seconds = getattr(
                self.settings.monitoring, "candidate_backoff_seconds", 180.0
            )

            adapters = self.network.list_adapters()
            multi = self._multi_interface(adapters) or (
                self.simulation is not None and len({p.interface for p in profiles if p.interface}) > 1
            )
            measurements: dict[str, NetworkMeasurement] = {}
            active = next((p for p in profiles if p.is_active), None)

            # Standby leak + VPN inspection (read-only; skipped in pure simulation)
            if self.simulation is None:
                limited = next((p for p in profiles if p.is_limited and p.interface), None)
                standby_if = None
                if limited and limited.interface and (not active or limited.interface != active.interface):
                    standby_if = limited.interface
                report = inspect_standby_leak(
                    preferred_interface=active.interface if active else None,
                    limited_interface=standby_if,
                )
                self._leak_warning = (
                    report.detail if (report.leak_risk_ipv4 or report.leak_risk_ipv6) else ""
                )
                self._vpn_active = vpn_owns_default_route() or report.vpn_active
                if self._vpn_active and not self.engine.paused:
                    self.engine.pause()
                    self.state.last_decision = "pause: VPN active — auto-switch suspended"
                    self.notifier.notify(
                        "SmartLink",
                        "VPN/tunnel detected. Automatic switching paused to avoid bypassing VPN policy.",
                    )

            if (
                active
                and active.interface
                and self.settings.data_budget.track_local_counters
                and self.simulation is None
            ):
                delta = self.usage_tracker.poll(active.interface)
                if delta and (delta.rx_delta or delta.tx_delta):
                    self.budget.record_usage(active.id, delta.rx_delta, delta.tx_delta)
                    self._last_rx_mbps = delta.rx_mbps
                    self._last_tx_mbps = delta.tx_mbps

            now_mono = time.monotonic()
            capacity_due = (
                now_mono - self._last_capacity_at
            ) >= self.settings.monitoring.capacity_sample_interval_seconds or self._tick <= 1
            for p in profiles:
                if not p.is_usable and not (active and p.id == active.id):
                    continue
                allow_probe = can_capacity_probe(
                    p,
                    active=active,
                    simulation=self.simulation is not None,
                    multi_interface=multi,
                )
                if allow_probe:
                    limited = p.is_limited
                    # Live: time-gated capacity on the active (or other real interfaces).
                    # Simulation: sample every cycle — free oracle, needed for deterministic tests.
                    if self.simulation is not None:
                        do_capacity = True
                    else:
                        do_capacity = capacity_due and (
                            active is None or p.id == active.id or multi
                        )
                    if do_capacity:
                        m = self.monitor.sample_capacity(p.id, p.interface, limited=limited)
                        if active and p.id == active.id and self.simulation is None:
                            self._last_capacity_at = now_mono
                    else:
                        m = self.monitor.probe_reachability(p.id, p.interface)
                else:
                    hist = self._historical_measurement(p.id)
                    m = inactive_placeholder(
                        p,
                        historical=hist,
                        stale_after=self.settings.monitoring.measurement_stale_after_seconds,
                    )
                    self.monitor.record(m)
                measurements[p.id] = m
                m.mark_stale_if_old(self.settings.monitoring.measurement_stale_after_seconds)

                if (
                    self.simulation is not None
                    and active
                    and p.id == active.id
                    and m.download_mbps is not None
                ):
                    self._last_rx_mbps = m.download_mbps
                    self._last_tx_mbps = m.upload_mbps or 0.0

                self.db.add_measurement(
                    {
                        "connection_id": m.connection_id,
                        "interface": m.interface,
                        "download_mbps": m.download_mbps,
                        "upload_mbps": m.upload_mbps,
                        "latency_ms": m.latency_ms,
                        "packet_loss_pct": m.packet_loss_pct,
                        "jitter_ms": m.jitter_ms,
                        "signal_strength": m.signal_strength,
                        "reachability": m.reachability.value,
                        "bytes_consumed_by_test": m.bytes_consumed_by_test,
                        "is_capacity_estimate": m.is_capacity_estimate,
                    }
                )
                if m.bytes_consumed_by_test:
                    self.budget.record_usage(p.id, m.bytes_consumed_by_test, 0)

            for p in profiles:
                if (
                    p.is_limited
                    and p.monthly_data_limit_bytes
                    and not self.budget.allow_use(
                        p.id, p.monthly_data_limit_bytes, hard_limit=p.hard_limit
                    )
                ):
                    p.auto_switch_enabled = False

            if not (self._vpn_active and self.simulation is None):
                decision, event = self.engine.evaluate_and_apply(profiles, measurements)
                self.state.last_decision = f"{decision.action}: {decision.detail}"
                if event:
                    self.db.add_switch_event(
                        {
                            "from_connection_id": event.from_connection_id,
                            "to_connection_id": event.to_connection_id,
                            "reason": event.reason.value,
                            "success": event.success,
                            "rolled_back": event.rolled_back,
                            "dry_run": event.dry_run,
                            "detail": event.detail,
                        }
                    )
                    self.notifier.notify(
                        "SmartLink switch",
                        f"{event.reason.value}: {event.from_connection_id} → {event.to_connection_id} "
                        f"({'ok' if event.success else 'failed'})",
                    )
                    if event.success and event.reason.value == "failback_unlimited":
                        self.budget.record_limited_avoided(5_000_000)

            # Periodic DB prune
            if self._tick - self._last_prune_tick >= 50:
                deleted = self.db.prune_measurements(self.settings.monitoring.measurement_retain_days)
                self._last_prune_tick = self._tick
                if deleted:
                    logger.info("Pruned %s old measurement rows", deleted)

            return self.refresh_status()

    def start(self, interval: float | None = None) -> None:
        if self._thread and self._thread.is_alive():
            return
        interval = interval or self.settings.monitoring.interval_seconds
        self._stop.clear()
        self.state.running = True

        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.monitor_once()
                except Exception as exc:  # noqa: BLE001
                    logger.exception("monitor cycle failed: %s", exc)
                self._stop.wait(interval)

        self._thread = threading.Thread(target=loop, name="smartlink-monitor", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self.state.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def save_settings(self) -> None:
        self.db.save_settings(self.settings)

    def manual_connect(self, connection_id: str) -> bool:
        if self._vpn_active and self.simulation is None:
            self.notifier.notify(
                "SmartLink",
                "Manual switch blocked while VPN owns default route (policy protection).",
            )
            return False
        ok, _ = self.network.switch_to(connection_id)
        self.refresh_status()
        return ok

    def shutdown(self) -> None:
        self.stop()
        self.save_settings()
