# SmartLink Network Selection Algorithm

Reference specification for the Python implementation and a future Rust port.
Both ports must produce equivalent decisions for identical inputs.

## Inputs

- `profiles[]`: connection id, category (`unlimited|limited|preferred|backup|disabled`), priority (int, lower = preferred), flags
- `measurements{id → sample}`: download_mbps?, latency_ms?, loss?, signal?, reachability, stale?, capacity_estimate?
- `settings.switching`: min_acceptable_mbps (7), recovery_threshold_mbps (10), preferred_target_mbps (20), cooldown_seconds (30), hysteresis_mbps (2)
- `settings.monitoring`: consecutive_low_samples (3), consecutive_recovery_samples (3)
- Engine state: paused, locked_id, last_switch_monotonic, low_streak{}, recovery_streak{}

## Scoring

```
score = speed_component + latency_component + loss_component + signal_component
if limited: score *= 0.45
if stale: score = -1
if reachability != OK: score = -10
```

Speed saturates around `preferred_target_mbps`. Speeds below `min_acceptable_mbps` are heavily discounted.

**Idle interface counters are never used as capacity.**

## Decision order

1. If paused → `stay/pause`
2. If locked → switch to locked id (manual)
3. If active unreachable → accelerated failover to best other candidate
4. If active is **limited**:
   - If an unlimited network has `consecutive_recovery_samples` above `recovery_threshold_mbps` (+ hysteresis rules) and cooldown clear → **failback**
   - Else stay on limited
5. If active is **unlimited**:
   - If speed ≥ min OR low_streak < consecutive_low → stay (optionally switch to significantly better preferred unlimited)
   - Else try other unlimited ≥ min → **low_speed switch**
   - Else try limited fallback → **fallback_limited**
   - Else stay (cooldown / no candidate)
6. If no active → best unlimited meeting min, else best limited

## Capacity probing rules (v0.3)

- **Simulation:** may sample all networks (oracle).
- **Live single-adapter:** HTTP capacity only for the **active** connection.
- Inactive SSIDs: historical non-stale sample or `reachability=unknown` — never probe via the active default route.
- **Live multi-interface:** may probe a different up interface (e.g. USB tether).
- Limited + `minimize_tests_on_limited`: skip capacity samples; reachability only.

## Safety

- Exclusive switch lock (no concurrent switches)
- On failure → rollback to previous connection id
- Cooldown after successful switch
- Stale measurements cannot keep a link “acceptable”
- VPN-owned default route → pause auto-switch (do not bypass)
- Dry-run backend records planned actions without calling NetworkManager
- Simulation backend is the shared functional test oracle
- Shared fixtures: `fixtures/policy/*.json`

## Demo oracle networks

| id | category | default Mbps |
|----|----------|--------------|
| primary-unlimited | unlimited | 18 |
| secondary-unlimited | unlimited | 12 |
| limited-5g | limited | 150 |

Identical functional tests must assert the same switch targets when these speeds are mutated.
