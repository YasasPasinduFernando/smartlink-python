"""Enumerations used across SmartLink."""

from __future__ import annotations

from enum import Enum, StrEnum, auto


class DeviceType(StrEnum):
    WIFI = "wifi"
    ETHERNET = "ethernet"
    USB_TETHER = "usb_tether"
    USB_WIFI = "usb_wifi"
    MODEM = "modem"
    BRIDGE = "bridge"
    LOOPBACK = "loopback"
    UNKNOWN = "unknown"


class ConnectionCategory(StrEnum):
    UNLIMITED = "unlimited"
    LIMITED = "limited"
    PREFERRED = "preferred"
    BACKUP = "backup"
    DISABLED = "disabled"


class InterfaceCapability(Enum):
    """Hardware capability flags — never assume simultaneous Wi-Fi."""

    SINGLE_WIFI = auto()
    MULTI_WIFI = auto()
    ETHERNET = auto()
    USB_TETHER = auto()
    MODEM = auto()


class ReachabilityState(StrEnum):
    OK = "ok"
    CAPTIVE_PORTAL = "captive_portal"
    DNS_FAILURE = "dns_failure"
    NO_ROUTE = "no_route"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"
    STALE = "stale"


class SwitchReason(StrEnum):
    MANUAL = "manual"
    LOW_SPEED = "low_speed"
    CONNECTIVITY_LOSS = "connectivity_loss"
    FALLBACK_LIMITED = "fallback_limited"
    FAILBACK_UNLIMITED = "failback_unlimited"
    PRIORITY = "priority"
    BUDGET_EXCEEDED = "budget_exceeded"
    ROLLBACK = "rollback"
    SIMULATION = "simulation"
