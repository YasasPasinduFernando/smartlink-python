"""Paths, constants, and environment configuration."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "SmartLink"
APP_ID = "io.github.smartlink.SmartLink"
ORG_NAME = "SmartLink"

# XDG-compliant user data locations
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
XDG_STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))

CONFIG_DIR = XDG_CONFIG_HOME / "smartlink"
DATA_DIR = XDG_DATA_HOME / "smartlink"
STATE_DIR = XDG_STATE_HOME / "smartlink"
CACHE_DIR = XDG_CACHE_HOME / "smartlink"

SETTINGS_PATH = CONFIG_DIR / "settings.json"
DATABASE_PATH = DATA_DIR / "smartlink.db"
USAGE_COUNTERS_PATH = STATE_DIR / "interface_counters.json"
LOG_DIR = STATE_DIR / "logs"

# Environment overrides (useful for tests and CI)
ENV_DRY_RUN = "SMARTLINK_DRY_RUN"
ENV_SIMULATION = "SMARTLINK_SIMULATION"
ENV_DB_PATH = "SMARTLINK_DB_PATH"
ENV_CONFIG_DIR = "SMARTLINK_CONFIG_DIR"


def ensure_dirs() -> None:
    """Create application directories if missing."""
    for path in (CONFIG_DIR, DATA_DIR, STATE_DIR, CACHE_DIR, LOG_DIR):
        path.mkdir(parents=True, exist_ok=True)


def resolve_db_path() -> Path:
    override = os.environ.get(ENV_DB_PATH)
    if override:
        return Path(override)
    ensure_dirs()
    return DATABASE_PATH


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
