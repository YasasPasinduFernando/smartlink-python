# SmartLink User Guide

## First launch

```bash
source .venv/bin/activate
smartlink --simulate   # learn the UI safely
```

For day-to-day use with NetworkManager:

```bash
smartlink              # dry-run by default (plans only)
smartlink --live       # apply real connection switches
```

## Dashboard

- Shows the active network, estimated capacity, latency/signal, auto-switch state, and adapters.
- Use the combo box + **Connect** for manual selection.
- **Pause auto-switch** temporarily stops automatic decisions.

Closing the window hides it to the system tray; monitoring continues. Use **Quit** from the tray to exit.

## Network management

1. Select a discovered or saved connection.
2. Set **Category**: `unlimited`, `limited`, `preferred`, `backup`, or `disabled`.
3. Set **Priority** (lower number = higher preference among equals).
4. Optionally set a monthly data limit (MB) for limited networks.
5. Save. Credentials remain in NetworkManager.

## Settings

| Setting | Default | Meaning |
|---------|---------|---------|
| Minimum acceptable speed | 7 Mbps | Below this, unlimited is considered too slow |
| Recovery threshold | 10 Mbps | Unlimited must recover above this to reclaim traffic |
| Preferred target | 20 Mbps | Scoring saturation point |
| Monitoring interval | 15 s | Background cycle period |
| Switching cooldown | 30 s | Minimum time between switches |
| Dry-run | on (live) | Plan without changing NM |
| Simulation | off | Use demo networks |

## Data protection

- Daily/monthly counters are stored locally in SQLite.
- Warnings fire at 50%, 75%, 90%, and 100% of a network’s configured limit.
- Hard limits can block auto-use of a limited network until emergency override.
- **Local totals are not ISP bills.**

## Single vs multiple adapters

- **Single Wi-Fi adapter:** switching SSIDs may briefly drop TCP sessions. SmartLink will not claim this is seamless.
- **Multiple adapters / USB tether:** limited 5G can stay available as a standby path; SmartLink still prefers unlimited when acceptable.
