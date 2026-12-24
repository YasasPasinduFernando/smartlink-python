"""Network-related domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from smartlink.models.enums import (
    ConnectionCategory,
    DeviceType,
    ReachabilityState,
    SwitchReason,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class AdapterInfo:
    """Physical or virtual network adapter."""

    name: str
    device_type: DeviceType
    mac_address: str | None = None
    driver: str | None = None
    is_up: bool = False
    supports_wifi: bool = False
    is_usb: bool = False
    vendor: str | None = None
    product: str | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)

    @property
    def is_managed_candidate(self) -> bool:
        return self.device_type in {
            DeviceType.WIFI,
            DeviceType.ETHERNET,
            DeviceType.USB_TETHER,
            DeviceType.USB_WIFI,
            DeviceType.MODEM,
        }


@dataclass(slots=True)
class ConnectionProfile:
    """A NetworkManager connection profile or simulated network."""

    id: str
    name: str
    ssid: str | None = None
    device_type: DeviceType = DeviceType.WIFI
    interface: str | None = None
    category: ConnectionCategory = ConnectionCategory.UNLIMITED
    priority: int = 100
    auto_switch_enabled: bool = True
    is_active: bool = False
    is_saved: bool = True
    signal_strength: int | None = None  # 0-100
    monthly_data_limit_bytes: int | None = None
    hard_limit: bool = False
    in_range: bool = False
    last_known_mbps: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_limited(self) -> bool:
        return self.category == ConnectionCategory.LIMITED

    @property
    def is_usable(self) -> bool:
        return self.category != ConnectionCategory.DISABLED and self.auto_switch_enabled


@dataclass(slots=True)
class NetworkMeasurement:
    """A single quality sample for a connection/interface."""

    connection_id: str
    interface: str | None
    download_mbps: float | None = None
    upload_mbps: float | None = None
    latency_ms: float | None = None
    packet_loss_pct: float | None = None
    jitter_ms: float | None = None
    signal_strength: int | None = None
    reachability: ReachabilityState = ReachabilityState.UNKNOWN
    idle_rx_mbps: float = 0.0
    idle_tx_mbps: float = 0.0
    bytes_consumed_by_test: int = 0
    is_capacity_estimate: bool = False
    is_stale: bool = False
    timestamp: datetime = field(default_factory=_utcnow)
    notes: str = ""

    def age_seconds(self, now: datetime | None = None) -> float:
        now = now or _utcnow()
        return max(0.0, (now - self.timestamp).total_seconds())

    def mark_stale_if_old(self, max_age_seconds: float, now: datetime | None = None) -> None:
        if self.age_seconds(now) > max_age_seconds:
            self.is_stale = True


@dataclass(slots=True)
class NetworkStatus:
    """Aggregated live status for the dashboard."""

    active_connection: ConnectionProfile | None = None
    adapters: list[AdapterInfo] = field(default_factory=list)
    available: list[ConnectionProfile] = field(default_factory=list)
    latest_measurement: NetworkMeasurement | None = None
    auto_switch_enabled: bool = True
    auto_switch_paused: bool = False
    locked_connection_id: str | None = None
    dry_run: bool = False
    simulation: bool = False
    message: str = ""
    # Instantaneous interface traffic (NOT capacity estimates)
    instantaneous_rx_mbps: float = 0.0
    instantaneous_tx_mbps: float = 0.0
    stability: float | None = None
    remaining_budget_bytes: int | None = None
    leak_warning: str = ""
    vpn_active: bool = False
    single_adapter: bool = True
    probe_bytes_estimate_per_day: float | None = None


@dataclass(slots=True)
class SwitchEvent:
    """Record of a connection switch attempt."""

    from_connection_id: str | None
    to_connection_id: str | None
    reason: SwitchReason
    success: bool
    dry_run: bool = False
    rolled_back: bool = False
    detail: str = ""
    timestamp: datetime = field(default_factory=_utcnow)
    measurement_snapshot: dict[str, Any] = field(default_factory=dict)
