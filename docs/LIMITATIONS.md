# Technical Limitations

- **Single-radio Wi-Fi switching:** Changing SSID/profile on a single Wi-Fi adapter is break-before-make and may interrupt SSH, VPN, calls, downloads, or WebSocket sessions.
- **No simultaneous Wi-Fi without hardware:** Multi-Wi-Fi capability is reported only when Linux exposes two or more Wi-Fi interfaces.
- **No bandwidth aggregation or load balancing:** Multiple active links are not bonded into a single faster pipe.
- **Local data counters ≠ ISP billing:** Host interface counters are estimates and may differ from carrier billing.
- **Probe interface binding (`SO_BINDTODEVICE`):** Best-effort and may fail under policy routing or VPN setups.
- **Standby leak remediation:** Read-only advisory hints only; SmartLink does not silently alter route metrics.
- **Live switching acceptance:** Automated CI and simulation tests pass; full live multi-network switching acceptance (Phases C/D) should be validated per host before relying on unattended `--live` mode.
