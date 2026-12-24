"""Network backend abstraction with dry-run, simulation, and live NM modes."""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from typing import Any

from smartlink.hardware.discovery import HardwareDetector
from smartlink.models.enums import ConnectionCategory, DeviceType
from smartlink.models.network import AdapterInfo, ConnectionProfile
from smartlink.network.nmcli import parse_terse_table, run_nmcli
from smartlink.simulation.engine import SimulationEngine

logger = logging.getLogger(__name__)

_DEVICE_TYPE_MAP = {
    "wifi": DeviceType.WIFI,
    "802-11-wireless": DeviceType.WIFI,
    "ethernet": DeviceType.ETHERNET,
    "802-3-ethernet": DeviceType.ETHERNET,
    "gsm": DeviceType.MODEM,
    "cdma": DeviceType.MODEM,
    "bt": DeviceType.UNKNOWN,
}


class NetworkBackend(ABC):
    """Interface for discovering and activating connections."""

    @abstractmethod
    def list_adapters(self) -> list[AdapterInfo]:
        raise NotImplementedError

    @abstractmethod
    def list_connections(self) -> list[ConnectionProfile]:
        raise NotImplementedError

    @abstractmethod
    def get_active(self) -> ConnectionProfile | None:
        raise NotImplementedError

    @abstractmethod
    def connect(self, connection_id: str, *, timeout: float = 25.0) -> bool:
        raise NotImplementedError

    @abstractmethod
    def disconnect_device(self, device: str) -> bool:
        raise NotImplementedError

    @property
    @abstractmethod
    def mode(self) -> str:
        raise NotImplementedError


class SimulationBackend(NetworkBackend):
    def __init__(self, engine: SimulationEngine) -> None:
        self.engine = engine

    @property
    def mode(self) -> str:
        return "simulation"

    def list_adapters(self) -> list[AdapterInfo]:
        return self.engine.list_adapters()

    def list_connections(self) -> list[ConnectionProfile]:
        return self.engine.list_connections()

    def get_active(self) -> ConnectionProfile | None:
        return self.engine.get_active()

    def connect(self, connection_id: str, *, timeout: float = 25.0) -> bool:
        return self.engine.connect(connection_id)

    def disconnect_device(self, device: str) -> bool:
        active = self.engine.get_active()
        if active and active.interface == device:
            self.engine.disconnect()
            return True
        return False


class NmcliBackend(NetworkBackend):
    """Live NetworkManager via nmcli. Never stores passwords."""

    def __init__(self, detector: HardwareDetector | None = None) -> None:
        self.detector = detector or HardwareDetector()
        self._category_overrides: dict[str, ConnectionCategory] = {}
        self._priority_overrides: dict[str, int] = {}

    @property
    def mode(self) -> str:
        return "nmcli"

    def set_category(self, connection_id: str, category: ConnectionCategory) -> None:
        self._category_overrides[connection_id] = category

    def set_priority(self, connection_id: str, priority: int) -> None:
        self._priority_overrides[connection_id] = priority

    def list_adapters(self) -> list[AdapterInfo]:
        return [a for a in self.detector.list_adapters() if a.name != "lo"]

    def list_connections(self) -> list[ConnectionProfile]:
        result = run_nmcli(["-t", "-f", "UUID,NAME,TYPE,DEVICE,ACTIVE", "connection", "show"])
        if not result.ok:
            logger.warning("Failed to list connections: %s", result.stderr)
            return []
        rows = parse_terse_table(result.stdout, ["UUID", "NAME", "TYPE", "DEVICE", "ACTIVE"])
        profiles: list[ConnectionProfile] = []
        for row in rows:
            dtype = _DEVICE_TYPE_MAP.get(row.get("TYPE", ""), DeviceType.UNKNOWN)
            # Keep wifi/ethernet/modem; skip virtual noise
            if (
                dtype in {DeviceType.UNKNOWN, DeviceType.BRIDGE, DeviceType.LOOPBACK}
                and row.get("TYPE") not in _DEVICE_TYPE_MAP
            ):
                continue
            cid = row["UUID"]
            ssid = None
            if dtype == DeviceType.WIFI:
                ssid = self._connection_ssid(cid)
            category = self._category_overrides.get(cid)
            if category is None:
                metered = self._connection_metered(cid)
                category = ConnectionCategory.LIMITED if metered else ConnectionCategory.UNLIMITED
            profiles.append(
                ConnectionProfile(
                    id=cid,
                    name=row.get("NAME") or cid,
                    ssid=ssid,
                    device_type=dtype,
                    interface=row.get("DEVICE") or None,
                    is_active=row.get("ACTIVE", "").lower() == "yes",
                    is_saved=True,
                    category=category,
                    priority=self._priority_overrides.get(cid, 100),
                )
            )
        scan = self._scan_wifi_index()
        for p in profiles:
            key = p.ssid or p.name
            info = scan.get(key)
            if info:
                p.in_range = True
                p.signal_strength = info.get("signal")
                if info.get("in_use"):
                    p.is_active = True
            elif p.is_active:
                p.in_range = True
        saved_ssids = {p.ssid for p in profiles if p.ssid} | {p.name for p in profiles}
        profiles.extend(self._unsaved_from_scan(scan, saved_ssids))
        return profiles

    def _connection_ssid(self, uuid: str) -> str | None:
        result = run_nmcli(["-g", "802-11-wireless.ssid", "connection", "show", "uuid", uuid], timeout=8.0)
        if not result.ok:
            return None
        ssid = (result.stdout or "").strip()
        return ssid or None

    def _connection_metered(self, uuid: str) -> bool:
        """Return True when NetworkManager marks a profile as metered (yes / guess-yes)."""
        result = run_nmcli(["-g", "connection.metered", "connection", "show", "uuid", uuid], timeout=8.0)
        if not result.ok:
            return False
        raw = (result.stdout or "").strip().lower()
        return raw in {"yes", "1", "guess-yes", "3"}

    def _scan_wifi_index(self) -> dict[str, dict]:
        result = run_nmcli(
            ["-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "device", "wifi", "list"],
            timeout=30.0,
        )
        if not result.ok:
            return {}
        rows = parse_terse_table(result.stdout, ["SSID", "SIGNAL", "SECURITY", "IN-USE"])
        index: dict[str, dict] = {}
        for row in rows:
            ssid = row.get("SSID") or ""
            if not ssid:
                continue
            signal = None
            try:
                signal = int(row.get("SIGNAL") or "0")
            except ValueError:
                signal = None
            prev = index.get(ssid)
            # Keep the strongest BSS for a given SSID
            if prev is None or (signal or 0) >= (prev.get("signal") or 0):
                index[ssid] = {
                    "signal": signal,
                    "in_use": row.get("IN-USE") == "*",
                    "security": row.get("SECURITY") or "",
                }
        return index

    def _unsaved_from_scan(self, scan: dict[str, dict], existing: set[str]) -> list[ConnectionProfile]:
        found: list[ConnectionProfile] = []
        for ssid, info in scan.items():
            if ssid in existing:
                continue
            found.append(
                ConnectionProfile(
                    id=f"scan:{ssid}",
                    name=ssid,
                    ssid=ssid,
                    device_type=DeviceType.WIFI,
                    is_saved=False,
                    is_active=bool(info.get("in_use")),
                    signal_strength=info.get("signal"),
                    in_range=True,
                    category=ConnectionCategory.UNLIMITED,
                    auto_switch_enabled=False,  # unsaved — manual only
                )
            )
        return found

    def get_active(self) -> ConnectionProfile | None:
        for profile in self.list_connections():
            if profile.is_active and profile.device_type != DeviceType.LOOPBACK:
                return profile
        return None

    def connect(self, connection_id: str, *, timeout: float = 25.0) -> bool:
        if connection_id.startswith("scan:"):
            ssid = connection_id.removeprefix("scan:")
            result = run_nmcli(["device", "wifi", "connect", ssid], timeout=timeout)
            return result.ok
        result = run_nmcli(["connection", "up", "uuid", connection_id], timeout=timeout)
        if not result.ok:
            # Fallback: treat id as connection name
            result = run_nmcli(["connection", "up", "id", connection_id], timeout=timeout)
        return result.ok

    def disconnect_device(self, device: str) -> bool:
        result = run_nmcli(["device", "disconnect", device], timeout=15.0)
        return result.ok


class DryRunBackend(NetworkBackend):
    """Wraps another backend but blocks real connect/disconnect mutations."""

    def __init__(self, inner: NetworkBackend) -> None:
        self.inner = inner
        self.planned_actions: list[dict[str, Any]] = []

    @property
    def mode(self) -> str:
        return f"dry-run:{self.inner.mode}"

    def list_adapters(self) -> list[AdapterInfo]:
        return self.inner.list_adapters()

    def list_connections(self) -> list[ConnectionProfile]:
        return self.inner.list_connections()

    def get_active(self) -> ConnectionProfile | None:
        return self.inner.get_active()

    def connect(self, connection_id: str, *, timeout: float = 25.0) -> bool:
        self.planned_actions.append({"action": "connect", "connection_id": connection_id})
        logger.info("[dry-run] would connect to %s", connection_id)
        return True

    def disconnect_device(self, device: str) -> bool:
        self.planned_actions.append({"action": "disconnect", "device": device})
        logger.info("[dry-run] would disconnect %s", device)
        return True


class NetworkManagerService:
    """High-level service with exclusive switching lock."""

    def __init__(self, backend: NetworkBackend) -> None:
        self.backend = backend
        self._switch_lock = threading.Lock()

    @property
    def mode(self) -> str:
        return self.backend.mode

    def list_adapters(self) -> list[AdapterInfo]:
        return self.backend.list_adapters()

    def list_connections(self) -> list[ConnectionProfile]:
        return self.backend.list_connections()

    def get_active(self) -> ConnectionProfile | None:
        return self.backend.get_active()

    def switch_to(
        self,
        connection_id: str,
        *,
        timeout: float = 25.0,
        rollback_to: str | None = None,
    ) -> tuple[bool, bool]:
        """
        Switch to a connection exclusively.

        Returns (success, rolled_back).
        """
        if not self._switch_lock.acquire(blocking=False):
            logger.warning("Switch already in progress — rejecting concurrent request")
            return False, False
        try:
            previous = rollback_to
            if previous is None:
                active = self.get_active()
                previous = active.id if active else None
            ok = self.backend.connect(connection_id, timeout=timeout)
            if ok:
                return True, False
            if previous and previous != connection_id:
                logger.warning("Switch to %s failed — rolling back to %s", connection_id, previous)
                restored = self.backend.connect(previous, timeout=timeout)
                return False, restored
            return False, False
        finally:
            self._switch_lock.release()


def create_backend(
    *,
    simulation: bool = False,
    dry_run: bool = True,
    simulation_engine: SimulationEngine | None = None,
) -> NetworkBackend:
    if simulation:
        engine = simulation_engine or SimulationEngine()
        backend: NetworkBackend = SimulationBackend(engine)
    else:
        backend = NmcliBackend()
    if dry_run and not simulation:
        # Simulation already sandboxed; dry-run wraps live NM only
        backend = DryRunBackend(backend)
    elif dry_run and simulation:
        # Allow simulation mutations for demos, but mark planned actions when requested
        backend = DryRunBackend(backend)
    return backend
