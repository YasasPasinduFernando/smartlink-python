# Changelog

All notable changes to this project will be documented in this file.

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
