"""Simulated multi-network environment with dynamic speeds.

Default demo networks:
- Primary Unlimited: 18 Mbps
- Secondary Unlimited Wi-Fi: 12 Mbps
- Limited 5G: 150 Mbps
"""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from smartlink.models.enums import ConnectionCategory, DeviceType, ReachabilityState
from smartlink.models.network import AdapterInfo, ConnectionProfile, NetworkMeasurement


@dataclass
class SimulatedNetwork:
    profile: ConnectionProfile
    download_mbps: float
    upload_mbps: float
    latency_ms: float = 25.0
    packet_loss_pct: float = 0.0
    jitter_ms: float = 2.0
    signal_strength: int = 80
    online: bool = True
    interface: str = "wlan0"


@dataclass
class SimulationState:
    networks: dict[str, SimulatedNetwork] = field(default_factory=dict)
    active_id: str | None = None
    adapters: list[AdapterInfo] = field(default_factory=list)
    tick: int = 0
    scripts: list[tuple[int, Callable[[SimulationEngine], None]]] = field(default_factory=list)


def demo_scenario() -> SimulationEngine:
    """Create the standard three-network demo used in tests and docs."""
    engine = SimulationEngine()
    engine.add_network(
        SimulatedNetwork(
            profile=ConnectionProfile(
                id="primary-unlimited",
                name="Primary Unlimited",
                ssid="Primary Unlimited",
                category=ConnectionCategory.UNLIMITED,
                priority=10,
                device_type=DeviceType.WIFI,
                interface="wlan0",
                signal_strength=75,
            ),
            download_mbps=18.0,
            upload_mbps=8.0,
            latency_ms=28.0,
            signal_strength=75,
            interface="wlan0",
        )
    )
    engine.add_network(
        SimulatedNetwork(
            profile=ConnectionProfile(
                id="secondary-unlimited",
                name="Secondary Unlimited Wi-Fi",
                ssid="Secondary Unlimited",
                category=ConnectionCategory.UNLIMITED,
                priority=20,
                device_type=DeviceType.WIFI,
                interface="wlan0",
                signal_strength=60,
            ),
            download_mbps=12.0,
            upload_mbps=5.0,
            latency_ms=35.0,
            signal_strength=60,
            interface="wlan0",
        )
    )
    engine.add_network(
        SimulatedNetwork(
            profile=ConnectionProfile(
                id="limited-5g",
                name="Limited 5G",
                ssid="Limited 5G",
                category=ConnectionCategory.LIMITED,
                priority=90,
                device_type=DeviceType.USB_TETHER,
                interface="usb0",
                signal_strength=95,
                monthly_data_limit_bytes=20 * 1024**3,  # 20 GiB demo budget
                hard_limit=False,
            ),
            download_mbps=150.0,
            upload_mbps=40.0,
            latency_ms=18.0,
            signal_strength=95,
            interface="usb0",
        )
    )
    engine.set_adapters(
        [
            AdapterInfo(
                name="wlan0",
                device_type=DeviceType.WIFI,
                supports_wifi=True,
                is_up=True,
                driver="sim_iwlwifi",
            ),
            AdapterInfo(
                name="usb0",
                device_type=DeviceType.USB_TETHER,
                is_usb=True,
                is_up=True,
                driver="rndis_host",
            ),
        ]
    )
    engine.connect("primary-unlimited")
    return engine


class SimulationEngine:
    """Thread-safe simulated NetworkManager + quality probe backend."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = SimulationState()
        self._switch_fail_ids: set[str] = set()

    def add_network(self, network: SimulatedNetwork) -> None:
        with self._lock:
            self._state.networks[network.profile.id] = network

    def set_adapters(self, adapters: list[AdapterInfo]) -> None:
        with self._lock:
            self._state.adapters = list(adapters)

    def list_adapters(self) -> list[AdapterInfo]:
        with self._lock:
            return copy.deepcopy(self._state.adapters)

    def list_connections(self) -> list[ConnectionProfile]:
        with self._lock:
            profiles: list[ConnectionProfile] = []
            for net in self._state.networks.values():
                profile = copy.deepcopy(net.profile)
                profile.is_active = profile.id == self._state.active_id
                profile.signal_strength = net.signal_strength
                profile.interface = net.interface
                profile.in_range = True
                profile.ssid = profile.ssid or profile.name
                profiles.append(profile)
            return profiles

    def get_active(self) -> ConnectionProfile | None:
        with self._lock:
            if not self._state.active_id:
                return None
            net = self._state.networks.get(self._state.active_id)
            if not net:
                return None
            profile = copy.deepcopy(net.profile)
            profile.is_active = True
            profile.interface = net.interface
            profile.signal_strength = net.signal_strength
            return profile

    def connect(self, connection_id: str) -> bool:
        with self._lock:
            if connection_id not in self._state.networks:
                return False
            if connection_id in self._switch_fail_ids:
                return False
            self._state.active_id = connection_id
            return True

    def disconnect(self) -> None:
        with self._lock:
            self._state.active_id = None

    def set_speed(self, connection_id: str, download_mbps: float, upload_mbps: float | None = None) -> None:
        with self._lock:
            net = self._state.networks[connection_id]
            net.download_mbps = download_mbps
            if upload_mbps is not None:
                net.upload_mbps = upload_mbps

    def set_online(self, connection_id: str, online: bool) -> None:
        with self._lock:
            self._state.networks[connection_id].online = online

    def force_switch_failure(self, connection_id: str, fail: bool = True) -> None:
        with self._lock:
            if fail:
                self._switch_fail_ids.add(connection_id)
            else:
                self._switch_fail_ids.discard(connection_id)

    def schedule(self, at_tick: int, action: Callable[[SimulationEngine], None]) -> None:
        with self._lock:
            self._state.scripts.append((at_tick, action))

    def tick(self, n: int = 1) -> None:
        """Advance simulation time and run scheduled speed-change scripts."""
        with self._lock:
            for _ in range(n):
                self._state.tick += 1
                due = [a for t, a in self._state.scripts if t == self._state.tick]
                for action in due:
                    action(self)

    @property
    def current_tick(self) -> int:
        with self._lock:
            return self._state.tick

    def measure(self, connection_id: str | None = None) -> NetworkMeasurement:
        with self._lock:
            cid = connection_id or self._state.active_id
            if not cid or cid not in self._state.networks:
                return NetworkMeasurement(
                    connection_id=cid or "",
                    interface=None,
                    reachability=ReachabilityState.NO_ROUTE,
                )
            net = self._state.networks[cid]
            if not net.online:
                return NetworkMeasurement(
                    connection_id=cid,
                    interface=net.interface,
                    download_mbps=0.0,
                    upload_mbps=0.0,
                    latency_ms=None,
                    packet_loss_pct=100.0,
                    signal_strength=net.signal_strength,
                    reachability=ReachabilityState.TIMEOUT,
                    is_capacity_estimate=True,
                    bytes_consumed_by_test=0,
                )
            # Simulate tiny probe cost (~50 KB) for capacity samples
            return NetworkMeasurement(
                connection_id=cid,
                interface=net.interface,
                download_mbps=net.download_mbps,
                upload_mbps=net.upload_mbps,
                latency_ms=net.latency_ms,
                packet_loss_pct=net.packet_loss_pct,
                jitter_ms=net.jitter_ms,
                signal_strength=net.signal_strength,
                reachability=ReachabilityState.OK,
                is_capacity_estimate=True,
                bytes_consumed_by_test=50_000,
            )

    def sleep_and_tick(self, seconds: float) -> None:
        """Helper for demos — advances one tick per second of wall time (best-effort)."""
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(0.2, max(0.0, end - time.time())))
            self.tick(1)
