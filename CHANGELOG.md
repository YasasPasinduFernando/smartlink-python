# Changelog

All notable changes to this project will be documented in this file.

## [0.4.3-beta.1] — 2026-12-27 (`0.4.3b1`)

### Fixed (Reported by Yash Parmar)

- **Strict interface binding on throughput, captive-portal, and reachability probes:** Fixed a critical bug reported by **Yash Parmar** against `v0.4.2-beta.1` where `sample_http_download()` ignored the target interface via an unbound `urllib.request.urlopen()` call and `_preflight_latency()` / `probe_reachability()` silently suppressed `SO_BINDTODEVICE` errors — allowing nonexistent or standby Wi-Fi interfaces to receive the active hotspot's speed score while consuming metered data.
- Replaced `urllib.request` with custom `http.client` bound connections (`_BoundHTTPConnection` / `_BoundHTTPSConnection`) supporting both **IPv4 and IPv6** and binding every socket strictly via `SO_BINDTODEVICE` with **zero silent fallback**.
- Added `validate_interface()` to reject invalid, nonexistent, down (`IFF_UP` unset / `operstate` not `up`/`unknown`), and disconnected (`carrier == 0`) interfaces before opening any socket.
- `check_captive_portal()` now binds strictly to the target interface and never follows redirects; `sample_http_download()` also rejects HTTP 3xx redirects as `CAPTIVE_PORTAL` and non-2xx statuses as `UNKNOWN` with 0 bytes consumed.
- `QualityMonitor.sample_capacity()` now refuses live unbound probes (`interface=None`) and skips capacity sampling if the bound captive/reachability check returns any state other than `OK`.
- `controller._multi_interface()` now counts only UP managed adapters, and `policy.can_capacity_probe()` requires a non-empty `interface` outside simulation mode.

### Added

- Isolated Linux network-namespace regression suite (`tests/unit/test_interface_binding.py`) verifying zero cross-interface leakage, `EPERM` fail-closed handling, IPv4 & IPv6 bound probes, metered link skip, redirect rejection, and VPN default-route detection.

## [0.4.2-beta.1] — 2026-12-25 (`0.4.2b1`)

### Fixed & Polished

- **Dark theme visual fixes:** Styled `QHeaderView`, `QTableCornerButton::section`, and `QMenu` in `dark.qss` (fixes white table header corner and pale system tray menu discovered during visual QA).
- **Fair multi-iteration benchmarks:** Fixed daemon status-path measurement (`$XDG_STATE_HOME/smartlink/status.json`); 5-run median startup is `285.15 ms`, idle `VmRSS` is `25.62 MiB`, `0.000%` idle CPU, offscreen PySide6 GUI `VmRSS` is `79.84 MiB`.
- **Verified mock probe cap:** Confirmed `sample_http_download(..., max_bytes=128000)` consumes exactly `128,000` bytes against a 262 KB mock HTTP server.
- **Screenshot pack:** Added real dark-themed system tray (`tray.png`) and populated fallback switch event in `analytics.png`.

## [0.4.1-beta.1] — 2026-12-25 (`0.4.1b1`)

### Security & Fixes

- **URL scheme validation:** Reject non-`http`/`https` schemes in `check_captive_portal()` and `sample_http_download()`, resolving Bandit `B310` (Medium).
- **No-redirect captive-portal checks:** Stop on HTTP 3xx responses directly without following redirects to untrusted portal login pages.
- **Explicit port support:** Honor custom ports in `_preflight_latency()`.
- **Fresh-boot cooldown fix:** Initialize `_last_switch_at` to `None` instead of `0.0` so `in_cooldown()` never triggers falsely when system uptime is less than `cooldown_seconds`.
- **Automatic metered-network detection:** Read NetworkManager's `connection.metered` (`yes` / `guess-yes`) when no manual category override exists.
- **Sanitized public release:** Removed host-specific identifiers, ISP-specific demo names, local restoration notes, and private history.

### Added

- Regression tests in `tests/unit/test_enhancements.py` covering URL scheme validation, redirect-free captive portal detection, fresh-boot cooldown, and metered profile mapping.
- Security audit (`bandit` + `pip-audit`) in CI workflow.
- Offscreen PySide6 GUI screenshots under `docs/screenshots/`.

## [0.4.0] — 2026-12-12

- Payload-only capacity timing (excluding TLS/TCP setup) after real-world measurement findings.
- Adaptive confirmation sampling near 7 / 10 Mbps thresholds on unlimited links.
- Trial-candidate selection with backoff for single-adapter hosts.

## [0.3.0] — 2026-12-09

- Single-adapter probe guard (`can_capacity_probe`).
- Read-only standby IPv4/IPv6 leak detection and VPN default-route pause.
- `--daemon` / `--gui-only` split.
- Lower default probe budgets (128 KB / 120 s) and DB retention pruning.
- Shared language-independent policy fixtures (`fixtures/policy/`).

## [0.2.0] — 2026-12-09

- Live HTTP sampler, captive portal checks, stability scoring, usage tracker, tray quick-connect.

## [0.1.0] — 2026-12-09

- Initial MVP: simulation engine, switching engine, PySide6 GUI, SQLite storage, dry-run NM backend.
