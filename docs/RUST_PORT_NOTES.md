# Notes for a Future `smartlink-rust` Port

This document captures technical decisions from the Python reference so a separate Rust repository can match behaviour without rewriting policy from scratch.

## Do not port into this repository

Keep Rust out of `smartlink` (Python). Create `smartlink-rust` later and share:

1. Functional tests from `docs/ALGORITHM.md` demo scenarios
2. Config schema from `docs/CONFIG_SCHEMA.md`
3. Benchmark metrics from `docs/BENCHMARKS.md` / `scripts/benchmark.py`

## Module mapping

| Python | Suggested Rust crate/module |
|--------|-----------------------------|
| `models` | `smartlink_core::models` |
| `hardware` | `smartlink_core::hardware` (netlink/sysfs) |
| `network` | `smartlink_core::nm` (nmcli or libnm) |
| `monitoring` | `smartlink_core::monitor` |
| `engine` | `smartlink_core::engine` |
| `data` / `db` | `smartlink_core::budget` + `rusqlite` |
| `simulation` | `smartlink_core::sim` (shared test oracle) |
| `ui` | `smartlink_ui` (egui/iced/relm4 — TBD) |
| `workers` | async runtime + channels |

## Hard requirements to preserve

- Prefer unlimited when ≥ 7 Mbps; limited 5G is last resort
- Recovery failback at 10 Mbps with consecutive samples + cooldown
- Idle traffic ≠ capacity
- Cap active probe bytes; minimize probes on limited links
- Dry-run / simulation modes mandatory for CI
- Never store Wi-Fi passwords; use NetworkManager profiles
- Detect single vs multi Wi-Fi; do not claim seamless single-radio roaming
- Do not bypass VPN / firewall policy

## Shared policy fixtures (v0.3)

Consume JSON files in `fixtures/policy/` unchanged:

- `prefer_unlimited_when_ok.json`
- `fallback_limited_when_unlimited_slow.json`
- `failback_when_unlimited_recovers.json`
- `connectivity_loss_failover.json`
- `cooldown_blocks_switch.json`
- `stale_measurement_ignored.json`

Python runner: `tests/unit/test_policy_fixtures.py`.

## Suggested comparison harness

Both implementations should expose a headless JSON report:

```json
{
  "active": "primary-unlimited",
  "decision": "stay",
  "test_bytes": 0,
  "rss_mb": 0,
  "startup_ms": 0
}
```

Run identical fixture folders and speed-mutation scripts; diff decisions.
