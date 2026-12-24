# Real-network acceptance procedure (requires explicit approval)

**Status:** procedure only — not executed without your approval.

This checklist validates SmartLink against live NetworkManager. Steps marked
**DISRUPTIVE** may drop connectivity briefly on a single Wi-Fi adapter.

## Preconditions

- [ ] Backup / note current SSID and VPN state
- [ ] Confirm `smartlink --dry-run` or `SMARTLINK_DRY_RUN=1` until approval
- [ ] Classify networks in the GUI (unlimited vs limited 5G)
- [ ] Confirm hardware: single vs multi adapter (`DEVELOPMENT_STATUS.md`)

## Phase A — Read-only (safe, no approval needed)

1. `smartlink --headless --once --dry-run`
2. Confirm discovered profiles match `nmcli connection show`
3. Confirm estimated probe MB/day printed
4. Confirm standby leak warning if a limited interface has a competing default route
5. Confirm VPN pause behaviour if a tunnel owns the default route

## Phase B — Live capacity sampling on **current** SSID only (low risk)

Requires approval: **YES / NO**

1. Temporarily allow live probes (still dry-run switching):  
   `smartlink --headless --once --dry-run -v`
2. Observe `bytes_consumed_by_test` and capacity estimate for the **active** link only
3. Verify disconnected SSIDs show capacity unknown / historical — never a fresh HTTP sample via the active route

## Phase C — Controlled switching (DISRUPTIVE)

Requires approval: **YES / NO**

1. `smartlink --live` (or daemon with live) on a maintenance window
2. Scripted scenarios:
   - Force low-speed condition (throttle / poor AP) → expect fallback to limited if configured
   - Restore unlimited → expect failback after recovery samples + cooldown
   - Fail a switch (invalid UUID) → expect rollback
3. Capture logs, switch_events table, and user-visible interruption notes

## Phase D — Standby limited interface isolation

Requires approval for metric changes: **YES / NO**

1. With USB tether present but unlimited active, run leak inspection
2. If leak risk: apply dry-run remediation commands manually after review
3. Verify IPv4 **and** IPv6 defaults prefer unlimited (`ip -4/-6 route show default`)

## Sign-off

| Phase | Approved by | Date | Result |
|-------|-------------|------|--------|
| A | | | |
| B | | | |
| C | | | |
| D | | | |
