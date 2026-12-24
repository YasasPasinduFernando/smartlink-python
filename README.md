# SmartLink (Python)

**Intelligent Network Manager for Linux** — prefer unlimited Wi-Fi when it meets your speed threshold, and fall back to metered/limited mobile data only when necessary.

Current release: **`v0.4.1-beta.1`** (`0.4.1b1`, Python reference implementation + PySide6 desktop GUI & tray).
For the separate Rust + GTK4 rewrite, see [smartlink-rust](https://github.com/YasasPasinduFernando/smartlink-rust).

> [!NOTE]
> SmartLink **does not** claim simultaneous multi-Wi-Fi connections on single-radio hardware, **does not** aggregate bandwidth across interfaces, and **does not** store Wi-Fi passwords. NetworkManager remains the credential store.

## Screenshots

| Dashboard | Networks |
|-----------|----------|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Networks](docs/screenshots/networks.png) |

| Analytics | Settings |
|-----------|----------|
| ![Analytics](docs/screenshots/analytics.png) | ![Settings](docs/screenshots/settings.png) |

*(Captured in `--simulate` mode using PySide6 offscreen rendering; no live network data shown.)*

## Features

- **Hardware-aware discovery:** detects Wi-Fi, Ethernet, USB tethering, and USB Wi-Fi adapters via sysfs without assuming multiple Wi-Fi radios.
- **Intelligent switching:** hysteresis, consecutive-sample confirmation, cooldown, rollback, and trial candidates for disconnected SSIDs on single-radio hosts.
- **Payload-timed capacity sampling:** measures download payload bytes (excluding TLS/TCP setup) with adaptive confirmation near the 7 / 10 Mbps thresholds.
- **Captive portal detection:** `generate_204`-style check using a no-redirect HTTP handler (detects 3xx/200 portals without following redirects to login pages) and strict `http`/`https` scheme validation.
- **Metered network awareness:** reads NetworkManager's `connection.metered` property (`yes` / `guess-yes`) automatically when no manual override is set.
- **VPN & standby-leak protection:** detects active VPN/tunnel interfaces and default routes; pauses auto-switching while a VPN owns default routing and reports standby limited-interface leak risks read-only.
- **Daemon / GUI split:** run `smartlink --daemon` independently of `smartlink --gui-only`; closing the GUI does not stop monitoring.
- **Data budgets & local persistence:** SQLite history, retention pruning, throttled interface counter snapshots, warnings, and optional hard limits.
- **Safe defaults:** simulation mode and dry-run mode by default; live switching requires explicit `--live`.

## Requirements

- Linux with NetworkManager (`nmcli`)
- Python 3.11+
- PySide6 (`>= 6.6`)

## Installation

```bash
git clone https://github.com/YasasPasinduFernando/smartlink-python.git
cd smartlink-python
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Optional user-local install / uninstall:

```bash
./scripts/install.sh
./scripts/uninstall.sh
```

## Quick start

```bash
# Safe simulation demo (no NetworkManager mutations)
smartlink --simulate

# Separate daemon + lightweight GUI client
smartlink --daemon --simulate &
smartlink --gui-only

# Single headless evaluation cycle
smartlink --simulate --headless --once

# Live NetworkManager discovery in dry-run (default; plans switches only)
smartlink --dry-run

# Apply live switches (explicit opt-in; disruptive on single Wi-Fi)
smartlink --live
```

## Simulation demo networks

| Network | Type | Simulated speed |
|---------|------|-----------------|
| Primary Unlimited | unlimited | 18 Mbps |
| Secondary Unlimited Wi-Fi | unlimited | 12 Mbps |
| Limited 5G | limited | 150 Mbps |

## Verification

```bash
ruff check src tests
QT_QPA_PLATFORM=offscreen pytest -q -p no:pytest-qt
bandit -q -r src
pip-audit
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Selection algorithm](docs/ALGORITHM.md)
- [Configuration schema](docs/CONFIG_SCHEMA.md)
- [Benchmarks](docs/BENCHMARKS.md)
- [User guide](docs/USER_GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Limitations](docs/LIMITATIONS.md)
- [Security](SECURITY.md)
- [Changelog](CHANGELOG.md)
- [Development status](DEVELOPMENT_STATUS.md)

## License

MIT — see [LICENSE](LICENSE).
