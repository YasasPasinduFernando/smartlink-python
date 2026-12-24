# Security Policy

## Safety model

- **No password storage:** SmartLink delegates all Wi-Fi credentials to NetworkManager.
- **Dry-run by default:** Live NetworkManager mutations require explicit `--live`.
- **No privilege escalation:** Neither the GUI nor the daemon runs as root or modifies firewall/VPN rules.
- **URL scheme restriction:** HTTP capacity and captive-portal probes strictly allow only `http://` and `https://` schemes, preventing `file://` or custom-scheme abuse.
- **No redirect following on captive probes:** Captive-portal checks detect `301/302/303/307/308` immediately without sending requests to untrusted login pages.
- **Subprocess safety:** All `nmcli` and `ip` invocations use fixed argument lists with `shell=False` and timeouts.
- **No telemetry:** Network metadata and usage estimates remain local under XDG directories.

## Automated checks

- `bandit -q -r src` — static security linting (0 High / 0 Medium issues)
- `pip-audit` — Python dependency vulnerability audit (0 known vulnerabilities)

## Reporting a vulnerability

Please open a private security advisory via GitHub Security Advisories on this repository rather than filing a public issue containing network details or credentials.
