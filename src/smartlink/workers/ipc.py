"""Simple daemon status IPC via filesystem (no privileged sockets required).

Daemon writes status JSON + pid. GUI-only mode polls status and does not own
the monitor thread. Closing the GUI never signals the daemon to stop.
"""

from __future__ import annotations

import json
import os
import signal
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from smartlink.config import STATE_DIR, ensure_dirs


def pid_path() -> Path:
    ensure_dirs()
    return STATE_DIR / "daemon.pid"


def status_path() -> Path:
    ensure_dirs()
    return STATE_DIR / "status.json"


@dataclass
class DaemonStatus:
    active_name: str | None = None
    active_id: str | None = None
    decision: str = ""
    simulation: bool = False
    dry_run: bool = True
    auto_paused: bool = False
    instantaneous_rx_mbps: float = 0.0
    instantaneous_tx_mbps: float = 0.0
    capacity_mbps: float | None = None
    remaining_budget_bytes: int | None = None
    leak_warning: str = ""
    vpn_active: bool = False
    test_bytes_consumed: int = 0
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DaemonStatus:
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


def write_pid() -> Path:
    path = pid_path()
    path.write_text(str(os.getpid()), encoding="utf-8")
    return path


def clear_pid() -> None:
    path = pid_path()
    if path.exists():
        path.unlink(missing_ok=True)


def daemon_pid() -> int | None:
    path = pid_path()
    if not path.exists():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def is_daemon_alive() -> bool:
    pid = daemon_pid()
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def write_status(status: DaemonStatus) -> None:
    status.updated_at = datetime.now(UTC).isoformat()
    path = status_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(status.to_dict(), indent=2), encoding="utf-8")
    tmp.replace(path)


def read_status() -> DaemonStatus | None:
    path = status_path()
    if not path.exists():
        return None
    try:
        return DaemonStatus.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, TypeError):
        return None


def request_daemon_stop() -> bool:
    """Send SIGTERM to daemon. Returns True if signal sent."""
    pid = daemon_pid()
    if pid is None:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False
