"""Domain models for SmartLink."""

from smartlink.models.enums import (
    ConnectionCategory,
    DeviceType,
    InterfaceCapability,
    ReachabilityState,
    SwitchReason,
)
from smartlink.models.network import (
    AdapterInfo,
    ConnectionProfile,
    NetworkMeasurement,
    NetworkStatus,
    SwitchEvent,
)
from smartlink.models.settings import AppSettings, DataBudgetSettings, MonitoringSettings

__all__ = [
    "AdapterInfo",
    "AppSettings",
    "ConnectionCategory",
    "ConnectionProfile",
    "DataBudgetSettings",
    "DeviceType",
    "InterfaceCapability",
    "MonitoringSettings",
    "NetworkMeasurement",
    "NetworkStatus",
    "ReachabilityState",
    "SwitchEvent",
    "SwitchReason",
]
