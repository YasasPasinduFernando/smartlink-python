# Phase C — controlled switching (NOT executed)

**Requires separate explicit approval.** Phase B approval does **not** authorize this.

On this laptop there is **one Wi-Fi radio**. Any SSID change **will drop** the current association, including Cursor/SSH/cloud sessions that ride this Wi-Fi.

## Protect the current session

1. Do **not** start Phase C from a Cursor cloud/agent session that depends on this Wi-Fi.
2. Use a **local terminal** on the laptop (physical keyboard). Keep a phone hotspot ready.
3. Note the current rollback target locally (SSID, profile name, UUID). Do not paste those identifiers into chat or commit them. Verify with `nmcli connection show` before the test.
4. Keep SmartLink in dry-run until the steps below.
5. Close nonessential downloads.

## Rollback command (run locally if anything fails)

```bash
nmcli connection up uuid <ROLLBACK_UUID>
# or:
nmcli connection up "<ROLLBACK_PROFILE>"
```

If Wi-Fi is stuck:

```bash
nmcli device wifi rescan
nmcli device connect wlan0
```

## Proposed sequence (after approval)

1. Confirm the active NM profile is the intended rollback target.
2. Start daemon **live** only after approval:  
   `smartlink --daemon --live`
3. GUI: `smartlink --gui-only` (closing GUI must not stop the daemon).
4. Classify:
   - Unlimited preferred: current home/unlimited Wi-Fi (and any other unlimited SSIDs)
   - Limited: in-range 5G/4G hotspot profiles as appropriate
5. Manual switch to one in-range limited SSID — **expect a brief disconnect**.
6. Confirm SmartLink reports the new active profile and measures capacity **after** association.
7. Wait for failback/recovery policy; or manually reconnect the rollback profile.
8. Force a failed switch (invalid UUID via a unit-style dry call) — rollback should restore previous profile.
9. Stop daemon. Leave the laptop on the rollback profile.

## What we will not do without Phase D approval

- `nmcli connection modify … ipv4.route-metric`
- Firewall / VPN / sysctl changes

## Approval

Reply with: **“Phase C approved”** and confirm you are at the laptop. Until then SmartLink stays dry-run for switching.
