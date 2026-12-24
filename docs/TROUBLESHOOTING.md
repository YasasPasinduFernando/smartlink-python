# Troubleshooting

## `nmcli` errors / NetworkManager unavailable

SmartLink needs NetworkManager for live mode. Check:

```bash
systemctl status NetworkManager
nmcli general
```

Use `--simulate` when NM is unavailable (CI, containers, remote sessions without D-Bus).

## GUI does not start

Ensure PySide6 is installed in the active venv and a display is available (`echo $DISPLAY`). For servers, use `--headless`.

## Switches not applying

Live mode defaults to dry-run. Pass `--live` explicitly. Confirm you are not paused or locked on another network.

## Unexpected data usage on limited 5G

- Confirm the network is categorized as `limited`.
- Enable hard limits if you need a hard stop.
- Standby interfaces may still receive OS traffic; raise the interface route metric in NetworkManager rather than expecting SmartLink to rewrite firewall/VPN policy.

## Capacity looks wrong while idle

Idle RX/TX counters are shown for diagnostics only. Capacity estimates come from explicit samples. If samples are stale, wait for the next monitoring cycle.

## Permission errors

Do not run the GUI as root. Connection activation uses the same privileges as your desktop NetworkManager session.
