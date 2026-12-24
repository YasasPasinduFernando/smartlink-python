"""SQLite store for settings, history, usage counters, and switch events."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from smartlink.models.settings import AppSettings


def _utcnow() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS connection_meta (
                    connection_id TEXT PRIMARY KEY,
                    name TEXT,
                    category TEXT NOT NULL DEFAULT 'unlimited',
                    priority INTEGER NOT NULL DEFAULT 100,
                    auto_switch_enabled INTEGER NOT NULL DEFAULT 1,
                    monthly_data_limit_bytes INTEGER,
                    hard_limit INTEGER NOT NULL DEFAULT 0,
                    extra_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id TEXT NOT NULL,
                    interface TEXT,
                    download_mbps REAL,
                    upload_mbps REAL,
                    latency_ms REAL,
                    packet_loss_pct REAL,
                    jitter_ms REAL,
                    signal_strength INTEGER,
                    reachability TEXT,
                    bytes_consumed_by_test INTEGER DEFAULT 0,
                    is_capacity_estimate INTEGER DEFAULT 0,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS data_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id TEXT NOT NULL,
                    day TEXT NOT NULL,
                    rx_bytes INTEGER NOT NULL DEFAULT 0,
                    tx_bytes INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(connection_id, day)
                );

                CREATE TABLE IF NOT EXISTS switch_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_connection_id TEXT,
                    to_connection_id TEXT,
                    reason TEXT,
                    success INTEGER,
                    rolled_back INTEGER,
                    dry_run INTEGER,
                    detail TEXT,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS budget_state (
                    connection_id TEXT PRIMARY KEY,
                    cycle_start TEXT NOT NULL,
                    warned_pct TEXT NOT NULL DEFAULT '[]',
                    override_active INTEGER NOT NULL DEFAULT 0
                );
                """
            )

    # --- settings ---
    def save_settings(self, settings: AppSettings) -> None:
        payload = json.dumps(settings.to_dict())
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO settings(key, value, updated_at) VALUES('app', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (payload, _utcnow()),
            )

    def load_settings(self) -> AppSettings:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key='app'").fetchone()
        if not row:
            return AppSettings()
        return AppSettings.from_dict(json.loads(row["value"]))

    # --- connection meta ---
    def upsert_connection_meta(self, meta: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO connection_meta(
                    connection_id, name, category, priority, auto_switch_enabled,
                    monthly_data_limit_bytes, hard_limit, extra_json
                ) VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(connection_id) DO UPDATE SET
                    name=excluded.name,
                    category=excluded.category,
                    priority=excluded.priority,
                    auto_switch_enabled=excluded.auto_switch_enabled,
                    monthly_data_limit_bytes=excluded.monthly_data_limit_bytes,
                    hard_limit=excluded.hard_limit,
                    extra_json=excluded.extra_json
                """,
                (
                    meta["connection_id"],
                    meta.get("name"),
                    meta.get("category", "unlimited"),
                    meta.get("priority", 100),
                    1 if meta.get("auto_switch_enabled", True) else 0,
                    meta.get("monthly_data_limit_bytes"),
                    1 if meta.get("hard_limit", False) else 0,
                    json.dumps(meta.get("extra_json") or {}),
                ),
            )

    def list_connection_meta(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM connection_meta").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["auto_switch_enabled"] = bool(item["auto_switch_enabled"])
            item["hard_limit"] = bool(item["hard_limit"])
            item["extra_json"] = json.loads(item["extra_json"] or "{}")
            result.append(item)
        return result

    # --- measurements ---
    def add_measurement(self, m: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO measurements(
                    connection_id, interface, download_mbps, upload_mbps, latency_ms,
                    packet_loss_pct, jitter_ms, signal_strength, reachability,
                    bytes_consumed_by_test, is_capacity_estimate, recorded_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    m["connection_id"],
                    m.get("interface"),
                    m.get("download_mbps"),
                    m.get("upload_mbps"),
                    m.get("latency_ms"),
                    m.get("packet_loss_pct"),
                    m.get("jitter_ms"),
                    m.get("signal_strength"),
                    m.get("reachability"),
                    m.get("bytes_consumed_by_test", 0),
                    1 if m.get("is_capacity_estimate") else 0,
                    m.get("recorded_at") or _utcnow(),
                ),
            )

    def recent_measurements(self, connection_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM measurements WHERE connection_id=?
                ORDER BY id DESC LIMIT ?
                """,
                (connection_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_capacity_measurement(self, connection_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM measurements
                WHERE connection_id=? AND is_capacity_estimate=1 AND download_mbps IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (connection_id,),
            ).fetchone()
        return dict(row) if row else None

    def prune_measurements(self, keep_days: int = 14) -> int:
        """Delete old measurement rows. Returns deleted count."""
        cutoff = datetime.now(UTC).timestamp() - keep_days * 86400
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM measurements WHERE recorded_at < ?", (cutoff_iso,))
            return cur.rowcount

    def measurement_count(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM measurements").fetchone()
        return int(row["c"]) if row else 0

    def db_size_bytes(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    # --- data usage ---
    def add_usage(self, connection_id: str, rx_bytes: int, tx_bytes: int, day: date | None = None) -> None:
        day_s = (day or datetime.now(UTC).date()).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO data_usage(connection_id, day, rx_bytes, tx_bytes)
                VALUES(?,?,?,?)
                ON CONFLICT(connection_id, day) DO UPDATE SET
                    rx_bytes = data_usage.rx_bytes + excluded.rx_bytes,
                    tx_bytes = data_usage.tx_bytes + excluded.tx_bytes
                """,
                (connection_id, day_s, rx_bytes, tx_bytes),
            )

    def usage_for_day(self, connection_id: str, day: date) -> tuple[int, int]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT rx_bytes, tx_bytes FROM data_usage WHERE connection_id=? AND day=?",
                (connection_id, day.isoformat()),
            ).fetchone()
        if not row:
            return 0, 0
        return int(row["rx_bytes"]), int(row["tx_bytes"])

    def usage_between(self, connection_id: str, start: date, end: date) -> tuple[int, int]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(rx_bytes),0) AS rx, COALESCE(SUM(tx_bytes),0) AS tx
                FROM data_usage
                WHERE connection_id=? AND day >= ? AND day <= ?
                """,
                (connection_id, start.isoformat(), end.isoformat()),
            ).fetchone()
        return int(row["rx"]), int(row["tx"])

    def daily_usage_rows(self, connection_id: str, start: date, end: date) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT day, rx_bytes, tx_bytes FROM data_usage
                WHERE connection_id=? AND day >= ? AND day <= ?
                ORDER BY day
                """,
                (connection_id, start.isoformat(), end.isoformat()),
            ).fetchall()
        return [dict(r) for r in rows]

    # --- switch events ---
    def add_switch_event(self, event: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO switch_events(
                    from_connection_id, to_connection_id, reason, success,
                    rolled_back, dry_run, detail, recorded_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    event.get("from_connection_id"),
                    event.get("to_connection_id"),
                    event.get("reason"),
                    1 if event.get("success") else 0,
                    1 if event.get("rolled_back") else 0,
                    1 if event.get("dry_run") else 0,
                    event.get("detail"),
                    event.get("recorded_at") or _utcnow(),
                ),
            )

    def list_switch_events(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM switch_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
