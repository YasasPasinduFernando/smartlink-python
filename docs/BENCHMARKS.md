# SmartLink Performance Benchmarks

Run (simulation only — no live network changes):

```bash
source .venv/bin/activate
python scripts/benchmark.py
```

Output is printed as JSON and written to `docs/BENCHMARKS.json`.

## Metrics (v0.3)

| Metric | Meaning | Verified how |
|--------|---------|--------------|
| `daemon_like.*` | Headless controller RSS/CPU/cycle | Simulated |
| `switching_path.*` | Fallback path cycle latency | Simulated |
| `multi_interface_sim.*` | Extra Ethernet-like iface in sim | Simulated |
| `endurance_120_cycles.*` | RSS/DB growth | Simulated |
| `monitoring_traffic_estimate.*` | Worst-case probe MB/hour/day | Calculated |
| GUI open / GUI closed RSS | PySide6 process | **Not measured** headless |
| Live switching latency | NM connect RTT | **Awaiting approval** |

Re-run after meaningful monitoring/engine changes and commit updated `BENCHMARKS.json`.
