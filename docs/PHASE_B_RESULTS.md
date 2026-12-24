# Phase B results — live capacity on current Wi-Fi

**Date:** 2026-12-12  
**Authorization:** Phase B approved. Phase C/D **not** executed.  
**Link:** current unlimited Wi-Fi (SSID/profile names omitted) / iface `wlan0`  
**Wi-Fi PHY:** ~144 MBit/s, signal −31 dBm (radio is not the bottleneck)  
**Captive portal:** not detected (`generate_204` OK)

## Reference (curl, 2 000 000 bytes, Cloudflare `__down`)

| Run | Wall Mbps | Bytes |
|-----|-----------|-------|
| 1 | 2.936 | 2 000 000 |
| 2 | 5.738 | 2 000 000 |
| 3 | 4.472 | 2 000 000 |

All three reference runs were **below 7 Mbps**. This SSID currently fails the default minimum.

## Original SmartLink sampler (wall-clock, includes TLS setup)

| Cap | Typical Mbps |
|-----|----------------|
| 32 KB | 0.26–0.33 |
| 64 KB | 0.53–0.61 |
| 128 KB | 0.67–1.00 |
| 256 KB | 1.31–1.62 |
| 512 KB | 1.90–2.49 |

128 KB **wall-clock** samples cannot be compared to a 7 Mbps threshold: they systematically under-report.

## Payload-only timing (setup excluded)

| Cap | Payload Mbps (examples) |
|-----|-------------------------|
| 128 KB | 1.70–2.99 |
| 256 KB | 3.34–4.01 |
| 2 MB | 2.71 |

Payload timing is closer to curl, but 128 KB still has variance. Classification vs 7 Mbps on **this** slow link is still “below 7” for both 128 KB payload and 2 MB reference. On a link near 7–10 Mbps, 128 KB alone is **not** reliable; v0.4 takes a confirmation sample when the first result is in the 4–14 Mbps band (unlimited links only).

## Disconnected SSIDs on this single adapter

SmartLink live probes are allowed only for the **active** profile. Other saved SSIDs and scan entries were **not** HTTP-probed (would measure the current association, not the other network).

Scan during the test showed the active SSID plus several in-range cellular-hotspot SSIDs (names omitted).

## 5G data protection on this laptop

The limited 5G profiles on this host are **Wi-Fi hotspots**, not a second interface. While associated to the current unlimited SSID, those hotspot SSIDs are not carrying traffic. Detection of a second-interface default-route leak applies when USB tether is present. SmartLink does **not** currently change route metrics (Phase D).

## Data used (approximate)

Phase B payload: ~3 MB SmartLink-size samples + ~6 MB curl reference + ~2.5 MB payload-timing follow-up ≈ **12 MB** application download, plus TLS/setup overhead. No NetworkManager association changes.
