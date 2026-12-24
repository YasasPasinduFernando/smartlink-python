# SmartLink Architecture

## Goals

1. Prefer unlimited networks when measured performance is acceptable.
2. Use limited mobile data only as a last-resort fallback.
3. Minimize test traffic, especially on limited links.
4. Keep the UI responsive; never run the GUI as root.
5. Fail safe: dry-run by default for live NetworkManager, rollback on failed switches.

## Package layout

```
src/smartlink/
  models/          # Enums and dataclasses
  hardware/        # Adapter discovery (sysfs)
  network/         # NM backends (nmcli, simulation, dry-run)
  monitoring/      # Reachability + capacity sampling
  engine/          # Switching decisions
  data/            # Data budgets / savings
  db/              # SQLite persistence
  notifications/   # Notification service
  platform/        # Linux helpers
  simulation/      # Demo environment
  workers/         # Controller + monitor loop
  ui/              # PySide6 GUI + tray
```

## Data flow

```
HardwareDetector ──┐
                   ├─► NetworkManagerService ─► SwitchingEngine ─► SwitchEvent / NM action
QualityMonitor ────┘         ▲                        │
                             │                        ▼
                        AppSettings / DB ◄──── DataBudgetManager
                             │
                             ▼
                     SmartLinkController ─► MainWindow / Tray
```

## Switching policy (summary)

1. If auto-switch is paused or locked → honor that.
2. If active link loses reachability → accelerated failover.
3. Prefer unlimited when download ≥ `min_acceptable_mbps` (default 7).
4. After consecutive low samples, try other unlimited networks.
5. If none meet the minimum → activate limited fallback.
6. While on limited, periodically test unlimited recovery ≥ `recovery_threshold_mbps` (default 10) with consecutive confirmations.
7. Cooldown + hysteresis prevent thrashing.
8. Failed switch attempts roll back to the previous working connection.

## Monitoring principles

- Idle `/sys/class/net/*/statistics` counters are **not** internet capacity.
- Full-bandwidth tests are avoided; samples are capped and configurable.
- Limited links minimize capacity tests (`minimize_tests_on_limited`).
- Measurements older than `measurement_stale_after_seconds` are marked stale.
- Interface binding for probes is best-effort (`SO_BINDTODEVICE`); VPN policy is never bypassed.

## Live monitoring details

- Captive portal: HTTP `generate_204` style check
- Capacity: capped HTTP Range download (`capacity_sample_max_bytes`)
- Instantaneous RX/TX: sysfs counters via `UsageTracker` (labeled separately from capacity)
- Stability: variance / reachability score over `stability_window`

See also [ALGORITHM.md](ALGORITHM.md) and [CONFIG_SCHEMA.md](CONFIG_SCHEMA.md).

## Future extension points

Interfaces are intentionally narrow so these can be added later without rewriting the MVP:

- Multi-interface load balancing / MPTCP
- Seamless tunnel-assisted switching
- Bandwidth aggregation
- Per-application routing
- Performance prediction models
- Non-Linux backends / separate `smartlink-rust` repository

These are **not** part of the current Python reference MVP.
