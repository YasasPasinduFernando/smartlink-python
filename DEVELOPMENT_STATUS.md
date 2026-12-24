# SmartLink (Python) — Development Status

Last updated: 2026-12-25  
Version: **`v0.4.1-beta.1`** (`0.4.1b1`, Python reference)

## Repository

- https://github.com/YasasPasinduFernando/smartlink-python (public)
- Stack: Python 3.11+ / 3.12 + PySide6 (desktop GUI + tray)
- Tests: **67 passed** (`pytest -q -p no:pytest-qt`, offscreen)
- Lint: `ruff check src tests` — **0 issues**
- Security: `bandit -q -r src -ll` — **0 issues**, `pip-audit` — **0 vulnerabilities**
- CI: GitHub Actions on push/PR (Python 3.11 & 3.12)

## Feature matrix

| Requirement | Status |
|-------------|--------|
| Prefer unlimited ≥ 7 Mbps | Implemented + policy fixtures |
| Limited 5G fallback / failback | Implemented + fixtures |
| Hysteresis / cooldown / rollback | Implemented + fixtures (fresh-boot fix in `0.4.1b1`) |
| Stale measurement handling | Implemented |
| Payload-timed HTTP capacity sampling | Implemented + adaptive near-threshold confirm |
| Captive portal detection | Implemented (redirect-free, `http`/`https` validated) |
| Metered network awareness | Implemented (`connection.metered` via `nmcli`) |
| Single-adapter false-capacity guard | Implemented |
| Standby IPv4/IPv6 leak detect | Implemented (read-only advisory hints) |
| VPN non-bypass | Implemented (pause on VPN default route) |
| Daemon / GUI split | Implemented (`--daemon` / `--gui-only`) |
| Desktop GUI + system tray | Implemented + screenshots captured |
| Data budgets / hard limit / override | Implemented |
| Live NM switching acceptance | **Not executed automatically** — requires explicit opt-in |

## Measured performance (simulation)

- Daemon idle `VmRSS`: **25.64 MiB** (`VmHWM`: **25.64 MiB**, 2 threads, **0.000%** idle CPU over 10 s)
- In-process endurance (120 cycles): **+0.11 MiB** RSS growth
- Default probe budget estimate: **~92.52 MB/day** worst-case on unlimited; **~0.22 MB/day** on limited + minimize
