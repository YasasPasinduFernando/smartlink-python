# SmartLink v0.3.0 Production Audit

## Host snapshot (read-only, 2026-12-09)

| Item | Result |
|------|--------|
| Wi-Fi | `wlan0` / iwlwifi / UP |
| Simultaneous Wi-Fi | **No** (`SINGLE_WIFI`) |
| Active NM profile | Home Wi-Fi |
| Saved Wi-Fi profiles | Multiple multiple ISP profiles (credentials remain in NM) |
| Default IPv4 | `wlan0` metric 600 |
| Default IPv6 | none observed |
| VPN/tun interfaces | none |
| Limited standby interface | none present now |

## Defects found and fixed

1. **False capacity on disconnected SSIDs** (critical) — fixed via `can_capacity_probe`.
2. **Stale samples could keep a link “acceptable”** — fixed in switcher.
3. **No standby IPv4/IPv6 leak detection** — added read-only inspector.
4. **GUI close vs monitoring** — daemon/GUI-only split; GUI quit does not SIGTERM daemon.
5. **Unbounded measurement table growth** — prune by retain days.
6. **Usage tracker wrote JSON every poll** — 30 s throttle.
7. **Excessive default probe budget** — 128 KB / 120 s defaults.
8. **VPN bypass risk** — pause auto-switch when VPN owns routing.

## Remaining known limitations

- Live interface binding for HTTP (`SO_BINDTODEVICE`) remains best-effort.
- Standby metric remediation is **dry-run only** until Phase D approval.
- Failback to another SSID on single radio requires connecting (disruptive) or
  historical samples — never invent live capacity through the wrong route.
- GUI RSS not measured without a display session in this audit run.
- Real switching acceptance not executed (see acceptance doc).

## Security notes

- No Wi-Fi passwords stored by SmartLink.
- Dry-run remains default without `--live`.
- Does not modify firewall or VPN configuration.
- subprocess calls limited to `nmcli` / `ip` with fixed argument lists.
