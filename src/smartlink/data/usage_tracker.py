"""Reboot-resilient interface byte counters.

Stores last-seen absolute sysfs counters so deltas survive process restarts.
Interface resets (counter wrap / drop to zero) are handled by treating a
lower absolute value as a reset and starting a fresh delta window.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class InterfaceDelta:
    interface: str
    rx_delta: int
    tx_delta: int
    rx_mbps: float
    tx_mbps: float


class UsageTracker:
    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._state: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    @staticmethod
    def read_counters(interface: str) -> tuple[int, int] | None:
        try:
            rx = int(Path(f"/sys/class/net/{interface}/statistics/rx_bytes").read_text())
            tx = int(Path(f"/sys/class/net/{interface}/statistics/tx_bytes").read_text())
            return rx, tx
        except OSError:
            return None

    def poll(self, interface: str, *, persist: bool = True) -> InterfaceDelta | None:
        counters = self.read_counters(interface)
        if counters is None:
            return None
        rx, tx = counters
        now = time.time()
        prev = self._state.get(interface)
        self._state[interface] = {"rx": rx, "tx": tx, "ts": now}
        last_save = float(self._state.get("_last_save_ts", 0))
        # Throttle disk writes to reduce I/O (every 30s or first write)
        if persist and (now - last_save >= 30.0 or not prev):
            self._state["_last_save_ts"] = now
            self._save()
        if not prev:
            return InterfaceDelta(interface, 0, 0, 0.0, 0.0)
        prev_rx = int(prev.get("rx", 0))
        prev_tx = int(prev.get("tx", 0))
        prev_ts = float(prev.get("ts", now))
        # Counter reset / wrap
        if rx < prev_rx or tx < prev_tx:
            logger.info("Counter reset detected on %s", interface)
            return InterfaceDelta(interface, 0, 0, 0.0, 0.0)
        dt = max(now - prev_ts, 1e-6)
        rx_d = rx - prev_rx
        tx_d = tx - prev_tx
        return InterfaceDelta(
            interface=interface,
            rx_delta=rx_d,
            tx_delta=tx_d,
            rx_mbps=(rx_d * 8) / dt / 1_000_000,
            tx_mbps=(tx_d * 8) / dt / 1_000_000,
        )
