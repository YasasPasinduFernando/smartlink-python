#!/usr/bin/env python3
"""SmartLink performance & endurance measurements (simulation — safe).

Scenarios:
- daemon-like headless controller
- idle monitoring cycles
- active switching path
- multi-interface simulation
- short endurance (memory / DB growth)
"""

from __future__ import annotations

import json
import os
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from smartlink.models.enums import ConnectionCategory, DeviceType  # noqa: E402
from smartlink.models.network import AdapterInfo, ConnectionProfile  # noqa: E402
from smartlink.models.settings import AppSettings  # noqa: E402
from smartlink.monitoring.policy import estimate_probe_bytes_per_hour  # noqa: E402
from smartlink.simulation.engine import SimulatedNetwork, demo_scenario  # noqa: E402
from smartlink.workers.controller import SmartLinkController  # noqa: E402


def rss_mb() -> float:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def make_controller(db: Path, sim=None) -> SmartLinkController:
    os.environ["SMARTLINK_DB_PATH"] = str(db)
    os.environ["SMARTLINK_SIMULATION"] = "1"
    settings = AppSettings(simulation_mode=True, dry_run=False)
    settings.switching.cooldown_seconds = 0.0
    settings.monitoring.interval_seconds = 0.05
    return SmartLinkController(settings, simulation_engine=sim or demo_scenario())


def timed(fn):
    t0 = time.perf_counter()
    result = fn()
    return result, (time.perf_counter() - t0) * 1000.0


def main() -> int:
    out_dir = ROOT / "docs"
    base = Path("/tmp/smartlink-bench-v03")
    base.mkdir(exist_ok=True)

    # --- startup / daemon ---
    db1 = base / "daemon.db"
    if db1.exists():
        db1.unlink()
    t0 = time.perf_counter()
    ctrl = make_controller(db1)
    startup_ms = (time.perf_counter() - t0) * 1000.0
    ctrl.monitor_once()
    rss_daemon = rss_mb()

    idle_times = []
    cpu0 = time.process_time()
    for _ in range(30):
        _, ms = timed(ctrl.monitor_once)
        idle_times.append(ms)
    cpu_idle = time.process_time() - cpu0
    rss_after_idle = rss_mb()

    # --- force switching path ---
    sim = ctrl.simulation
    assert sim is not None
    sim.set_speed("primary-unlimited", 3.0)
    sim.set_speed("secondary-unlimited", 2.0)
    switch_times = []
    for _ in range(8):
        _, ms = timed(ctrl.monitor_once)
        switch_times.append(ms)
    active = sim.get_active()
    switch_latency = {
        "cycle_ms_avg": round(statistics.mean(switch_times), 2),
        "active_after": active.id if active else None,
    }

    # --- multi-interface sim ---
    db2 = base / "multi.db"
    if db2.exists():
        db2.unlink()
    multi = demo_scenario()
    multi.add_network(
        SimulatedNetwork(
            profile=ConnectionProfile(
                id="eth-unlimited",
                name="Ethernet Unlimited",
                category=ConnectionCategory.UNLIMITED,
                priority=5,
                device_type=DeviceType.ETHERNET,
                interface="eth0",
            ),
            download_mbps=100.0,
            upload_mbps=100.0,
            interface="eth0",
        )
    )
    multi.set_adapters(
        multi.list_adapters()
        + [
            AdapterInfo(
                name="eth0", device_type=DeviceType.ETHERNET, is_up=True, driver="sim_e1000"
            )
        ]
    )
    ctrl_m = make_controller(db2, sim=multi)
    multi_times = []
    for _ in range(15):
        _, ms = timed(ctrl_m.monitor_once)
        multi_times.append(ms)
    rss_multi = rss_mb()

    # --- endurance ---
    db3 = base / "endurance.db"
    if db3.exists():
        db3.unlink()
    ctrl_e = make_controller(db3)
    rss_start = rss_mb()
    size_start = ctrl_e.db.db_size_bytes()
    for i in range(120):
        ctrl_e.monitor_once()
    rss_end = rss_mb()
    size_end = ctrl_e.db.db_size_bytes()
    pruned = ctrl_e.db.prune_measurements(14)

    estimate = estimate_probe_bytes_per_hour(
        interval_seconds=20,
        capacity_every_n_cycles=6,
        capacity_sample_max_bytes=128_000,
        minimize_tests_on_limited=True,
        active_is_limited=False,
        capacity_sample_interval_seconds=120,
    )
    estimate_limited = estimate_probe_bytes_per_hour(
        interval_seconds=20,
        capacity_every_n_cycles=6,
        capacity_sample_max_bytes=128_000,
        minimize_tests_on_limited=True,
        active_is_limited=True,
        capacity_sample_interval_seconds=120,
    )

    result = {
        "version": "0.4.1b1",
        "mode": "simulation",
        "gui": "not measured in this headless script (see notes)",
        "daemon_like": {
            "startup_ms": round(startup_ms, 2),
            "rss_mb_after_start": round(rss_daemon, 2),
            "idle_cycle_ms_avg": round(statistics.mean(idle_times), 2),
            "idle_cycle_ms_p95": round(sorted(idle_times)[int(0.95 * (len(idle_times) - 1))], 2),
            "cpu_seconds_30_idle_cycles": round(cpu_idle, 4),
            "rss_mb_after_idle": round(rss_after_idle, 2),
            "test_bytes_consumed": ctrl.monitor.test_bytes_consumed,
        },
        "switching_path": switch_latency,
        "multi_interface_sim": {
            "cycle_ms_avg": round(statistics.mean(multi_times), 2),
            "rss_mb": round(rss_multi, 2),
        },
        "endurance_120_cycles": {
            "rss_mb_start": round(rss_start, 2),
            "rss_mb_end": round(rss_end, 2),
            "rss_growth_mb": round(rss_end - rss_start, 2),
            "db_bytes_start": size_start,
            "db_bytes_end": size_end,
            "db_growth_bytes": size_end - size_start,
            "rows_after_prune": ctrl_e.db.measurement_count(),
            "pruned_now": pruned,
        },
        "monitoring_traffic_estimate": {
            "unlimited_active_MB_per_hour": round(estimate["megabytes_per_hour"], 3),
            "unlimited_active_MB_per_day": round(estimate["megabytes_per_day"], 3),
            "limited_minimize_MB_per_day": round(estimate_limited["megabytes_per_day"], 3),
            "notes": [
                "Estimates assume configured capacity_sample_max_bytes per capacity cycle.",
                "Live values depend on early-EOF from servers; may be lower.",
                "GUI RSS not included; expect PySide6 to add tens of MB when open.",
            ],
        },
        "verification_class": {
            "implemented": True,
            "simulated_benchmarks": True,
            "real_network_switching": False,
            "real_gui_rss": False,
        },
        "note": "No live NetworkManager mutations were performed.",
    }

    out = out_dir / "BENCHMARKS.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    ctrl.shutdown()
    ctrl_m.shutdown()
    ctrl_e.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
