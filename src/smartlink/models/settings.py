"""Application settings models with safe defaults."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, TypeVar

T = TypeVar("T")


def _from_known(cls: type[T], data: dict[str, Any]) -> T:
    allowed = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return cls(**{k: v for k, v in data.items() if k in allowed})  # type: ignore[misc]


@dataclass(slots=True)
class MonitoringSettings:
    """Network quality monitoring parameters."""

    interval_seconds: float = 20.0
    lightweight_check_interval_seconds: float = 5.0
    capacity_sample_interval_seconds: float = 120.0
    # 128 KB is enough to classify ~7 Mbps without multi-MB downloads
    capacity_sample_max_bytes: int = 128_000
    capacity_confirm_bytes: int = 384_000
    measurement_stale_after_seconds: float = 90.0
    consecutive_low_samples: int = 3
    consecutive_recovery_samples: int = 3
    minimize_tests_on_limited: bool = True
    capacity_every_n_cycles: int = 6
    measurement_retain_days: int = 14
    candidate_backoff_seconds: float = 180.0


@dataclass(slots=True)
class SwitchingSettings:
    """Intelligent switching thresholds and timing."""

    min_acceptable_mbps: float = 7.0
    preferred_target_mbps: float = 20.0
    recovery_threshold_mbps: float = 10.0
    cooldown_seconds: float = 30.0
    switch_timeout_seconds: float = 25.0
    accelerated_failover_seconds: float = 5.0
    hysteresis_mbps: float = 2.0
    stability_window: int = 5


@dataclass(slots=True)
class DataBudgetSettings:
    """Per-network and global data budget configuration."""

    billing_reset_day: int = 1  # day of month 1-28
    warn_at_pct: tuple[int, ...] = (50, 75, 90, 100)
    track_local_counters: bool = True
    distinguish_from_isp_billing: bool = True
    emergency_override: bool = False


@dataclass(slots=True)
class AppSettings:
    """Top-level application settings."""

    theme: str = "dark"  # light | dark
    start_minimized: bool = False
    autostart: bool = False
    notifications_enabled: bool = True
    dry_run: bool = True  # safe default — never switch without intent
    simulation_mode: bool = False
    monitoring: MonitoringSettings = field(default_factory=MonitoringSettings)
    switching: SwitchingSettings = field(default_factory=SwitchingSettings)
    data_budget: DataBudgetSettings = field(default_factory=DataBudgetSettings)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        monitoring = _from_known(MonitoringSettings, data.get("monitoring") or {})
        switching = _from_known(SwitchingSettings, data.get("switching") or {})
        budget_raw = dict(data.get("data_budget") or {})
        if "warn_at_pct" in budget_raw and isinstance(budget_raw["warn_at_pct"], list):
            budget_raw["warn_at_pct"] = tuple(budget_raw["warn_at_pct"])
        data_budget = _from_known(DataBudgetSettings, budget_raw)
        return cls(
            theme=data.get("theme", "dark"),
            start_minimized=bool(data.get("start_minimized", False)),
            autostart=bool(data.get("autostart", False)),
            notifications_enabled=bool(data.get("notifications_enabled", True)),
            dry_run=bool(data.get("dry_run", True)),
            simulation_mode=bool(data.get("simulation_mode", False)),
            monitoring=monitoring,
            switching=switching,
            data_budget=data_budget,
        )
