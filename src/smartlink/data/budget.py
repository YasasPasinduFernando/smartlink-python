"""Limited-data protection: counters, warnings, hard limits, savings estimates.

Local measurements are distinct from ISP billing figures.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from smartlink.db.store import Database
from smartlink.models.settings import DataBudgetSettings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BudgetStatus:
    connection_id: str
    cycle_start: date
    cycle_end: date
    used_bytes: int
    limit_bytes: int | None
    used_pct: float | None
    remaining_bytes: int | None
    hard_limit: bool
    blocked: bool
    warnings_triggered: list[int]
    note: str = (
        "Figures are measured locally on this device and may differ from ISP billing."
    )


class DataBudgetManager:
    def __init__(
        self,
        db: Database,
        settings: DataBudgetSettings | None = None,
        *,
        on_warning: Callable[[str, int, BudgetStatus], None] | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or DataBudgetSettings()
        self.on_warning = on_warning
        self._warned: dict[str, set[int]] = {}
        self._override = False
        self._savings_bytes = 0  # estimated bytes avoided on limited links

    def set_emergency_override(self, active: bool) -> None:
        self._override = active
        self.settings.emergency_override = active

    @property
    def emergency_override(self) -> bool:
        return self._override or self.settings.emergency_override

    def record_usage(self, connection_id: str, rx_bytes: int, tx_bytes: int) -> None:
        self.db.add_usage(connection_id, max(0, rx_bytes), max(0, tx_bytes))

    def record_limited_avoided(self, bytes_avoided: int) -> None:
        self._savings_bytes += max(0, bytes_avoided)

    @property
    def estimated_savings_bytes(self) -> int:
        return self._savings_bytes

    def billing_cycle(self, today: date | None = None) -> tuple[date, date]:
        today = today or datetime.now(UTC).date()
        reset = min(max(self.settings.billing_reset_day, 1), 28)
        if today.day >= reset:
            start = date(today.year, today.month, reset)
        else:
            # previous month
            first = date(today.year, today.month, 1)
            prev = first - timedelta(days=1)
            start = date(prev.year, prev.month, reset)
        # end is day before next reset
        if start.month == 12:
            next_start = date(start.year + 1, 1, reset)
        else:
            next_start = date(start.year, start.month + 1, reset)
        end = next_start - timedelta(days=1)
        return start, end

    def status(
        self,
        connection_id: str,
        limit_bytes: int | None,
        *,
        hard_limit: bool = False,
        today: date | None = None,
    ) -> BudgetStatus:
        start, end = self.billing_cycle(today)
        rx, tx = self.db.usage_between(connection_id, start, end)
        used = rx + tx
        used_pct = None
        remaining = None
        if limit_bytes and limit_bytes > 0:
            used_pct = (used / limit_bytes) * 100.0
            remaining = max(0, limit_bytes - used)
        blocked = bool(
            hard_limit
            and limit_bytes
            and used >= limit_bytes
            and not self.emergency_override
        )
        warnings: list[int] = []
        if used_pct is not None:
            for threshold in self.settings.warn_at_pct:
                if used_pct >= threshold:
                    warnings.append(threshold)
                    previously = self._warned.setdefault(connection_id, set())
                    if threshold not in previously:
                        previously.add(threshold)
                        status = BudgetStatus(
                            connection_id=connection_id,
                            cycle_start=start,
                            cycle_end=end,
                            used_bytes=used,
                            limit_bytes=limit_bytes,
                            used_pct=used_pct,
                            remaining_bytes=remaining,
                            hard_limit=hard_limit,
                            blocked=blocked,
                            warnings_triggered=warnings,
                        )
                        if self.on_warning:
                            self.on_warning(connection_id, threshold, status)
        return BudgetStatus(
            connection_id=connection_id,
            cycle_start=start,
            cycle_end=end,
            used_bytes=used,
            limit_bytes=limit_bytes,
            used_pct=used_pct,
            remaining_bytes=remaining,
            hard_limit=hard_limit,
            blocked=blocked,
            warnings_triggered=warnings,
        )

    def allow_use(
        self,
        connection_id: str,
        limit_bytes: int | None,
        *,
        hard_limit: bool = False,
        today: date | None = None,
    ) -> bool:
        return not self.status(
            connection_id, limit_bytes, hard_limit=hard_limit, today=today
        ).blocked
