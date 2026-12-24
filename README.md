# SmartLink (Python)

**Intelligent Network Manager for Linux** — prefer unlimited Wi-Fi when it meets your speed threshold, and fall back to metered/limited mobile data only when necessary.

Current release: **`v0.4.2-beta.1`** (`0.4.2b1`, Python reference implementation + PySide6 desktop GUI & tray).
For the separate Rust + GTK4 rewrite, see [smartlink-rust](https://github.com/YasasPasinduFernando/smartlink-rust).

> [!NOTE]
> SmartLink **does not** claim simultaneous multi-Wi-Fi connections on single-radio hardware, **does not** aggregate bandwidth across interfaces, and **does not** store Wi-Fi passwords. NetworkManager remains the credential store.

## Screenshots (PySide6 Desktop GUI & System Tray — Simulation Mode)

| Dashboard | Networks |
|-----------|----------|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Networks](docs/screenshots/networks.png) |

| Analytics | Settings |
|-----------|----------|
| ![Analytics](docs/screenshots/analytics.png) | ![Settings](docs/screenshots/settings.png) |

![System Tray](docs/screenshots/tray.png)

## Features

- **Hardware-aware discovery:** detects Wi-Fi, Ethernet, USB tethering, and USB Wi-Fi adapters via sysfs without assuming multiple Wi-Fi radios.
- **Intelligent switching:** hysteresis, consecutive-sample confirmation, cooldown (fresh-boot fix included), rollback, and trial candidates with backoff for single-radio hosts.
- **Payload-timed capacity sampling:** excludes TLS/TCP setup with adaptive confirmation near configurable thresholds (verified exact `128,000 B` cap against mock HTTP server).
- **Captive portal detection:** `generate_204`-style check with a no-redirect handler and strict `http`/`https` scheme validation (resolves Bandit `B310`).
- **Metered network awareness:** reads NetworkManager's `connection.metered` property (`yes` / `guess-yes`).
- **VPN & standby-leak protection:** read-only `ip route`/`ip link` inspection pauses auto-switching while a VPN owns default routing.
- **Daemon / GUI split:** `--daemon` and `--gui-only` operate independently via `$XDG_STATE_HOME/smartlink/status.json`.
- **Dark-themed desktop UI & tray:** PySide6 window with polished dark `QHeaderView`, `QTableCornerButton`, and `QMenu` styling.

## Measured Performance (Simulation, 5-Iteration Median)

| Metric | Python `v0.4.2-beta.1` | Rust `v0.2.0-beta.1` |
|--------|------------------------|----------------------|
| Daemon idle `VmRSS` | 25.62 MiB | **8.24 MiB** |
| Daemon idle CPU (10 s) | **0.000%** | **0.000%** |
| Daemon cold start to ready | 285.15 ms (`status.json`) | **162.30 ms** (IPC socket) |
| GUI `VmRSS` | **79.84 MiB** *(PySide6 offscreen)* | 144.20 MiB *(GTK4 cairo/Xvfb)* |
| Mock probe bytes @ 128 KB cap | **128,000 B** (exact) | capped |

## Verification

- `ruff check src tests` — **0 issues**
- `QT_QPA_PLATFORM=offscreen pytest -q -p no:pytest-qt` — **67 passed**
- `bandit -q -r src -ll` — **0 issues**
- `pip-audit` — **0 known vulnerabilities**
- `gitleaks` & `trufflehog` — **0 secrets found**

## Installation & Quick Start

```bash
git clone https://github.com/YasasPasinduFernando/smartlink-python.git
cd smartlink-python
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

smartlink --simulate
smartlink --daemon --simulate &
smartlink --gui-only
```

## License

MIT — see [LICENSE](LICENSE).
