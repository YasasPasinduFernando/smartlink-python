# SmartLink Configuration Schema

Persisted as JSON inside SQLite `settings` table key `app`, and mirrored conceptually for a future Rust port.

## Root object (`AppSettings`)

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| theme | string | `"dark"` | `dark` \| `light` |
| start_minimized | bool | false | |
| autostart | bool | false | optional systemd user unit |
| notifications_enabled | bool | true | |
| dry_run | bool | true | safe default for live NM |
| simulation_mode | bool | false | |
| monitoring | object | see below | |
| switching | object | see below | |
| data_budget | object | see below | |

### `monitoring`

| Field | Type | Default |
|-------|------|---------|
| interval_seconds | float | 20 |
| lightweight_check_interval_seconds | float | 5 |
| capacity_sample_interval_seconds | float | 120 |
| capacity_sample_max_bytes | int | 128000 |
| measurement_stale_after_seconds | float | 90 |
| consecutive_low_samples | int | 3 |
| consecutive_recovery_samples | int | 3 |
| minimize_tests_on_limited | bool | true |
| capacity_every_n_cycles | int | 6 |
| measurement_retain_days | int | 14 |

### `switching`

| Field | Type | Default |
|-------|------|---------|
| min_acceptable_mbps | float | **7** |
| preferred_target_mbps | float | 20 |
| recovery_threshold_mbps | float | **10** |
| cooldown_seconds | float | **30** |
| switch_timeout_seconds | float | 25 |
| accelerated_failover_seconds | float | 5 |
| hysteresis_mbps | float | 2 |
| stability_window | int | 5 |

### `data_budget`

| Field | Type | Default |
|-------|------|---------|
| billing_reset_day | int 1–28 | 1 |
| warn_at_pct | int[] | [50,75,90,100] |
| track_local_counters | bool | true |
| distinguish_from_isp_billing | bool | true |
| emergency_override | bool | false |

## Connection metadata (`connection_meta` table)

| Field | Type | Notes |
|-------|------|-------|
| connection_id | string | NM UUID or sim id |
| name | string | |
| category | string | unlimited/limited/preferred/backup/disabled |
| priority | int | lower = higher preference |
| auto_switch_enabled | bool | |
| monthly_data_limit_bytes | int? | |
| hard_limit | bool | block auto-use at 100% |
| extra_json | object | forward-compatible |

## Environment overrides

| Variable | Effect |
|----------|--------|
| `SMARTLINK_SIMULATION=1` | force simulation backend |
| `SMARTLINK_DRY_RUN=1` | wrap live NM with dry-run |
| `SMARTLINK_DB_PATH` | SQLite path |
| `SMARTLINK_CONFIG_DIR` | reserved |

## CLI modes (v0.3)

| Flag | Behaviour |
|------|-----------|
| (default GUI) | Embedded monitor unless daemon already running |
| `--daemon` | Headless monitor + pid/status IPC |
| `--gui-only` | GUI polls daemon; quit does not stop daemon |
| `--headless` / `--once` | Monitor without GUI |
| `--live` | Allow NM connect mutations |
| `--simulate` | Demo backend |

## Paths (XDG)

- Config: `~/.config/smartlink/`
- Data DB: `~/.local/share/smartlink/smartlink.db`
- State counters: `~/.local/state/smartlink/interface_counters.json`
- Daemon pid/status: `~/.local/state/smartlink/daemon.pid`, `status.json`
