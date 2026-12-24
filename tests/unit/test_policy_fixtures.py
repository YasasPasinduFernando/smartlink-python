"""Execute language-independent policy fixtures against the Python engine."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from smartlink.engine.switcher import SwitchingEngine
from smartlink.models.enums import ConnectionCategory, DeviceType, ReachabilityState
from smartlink.models.network import ConnectionProfile, NetworkMeasurement
from smartlink.models.settings import MonitoringSettings, SwitchingSettings
from smartlink.monitoring.quality import QualityMonitor
from smartlink.network.manager import NetworkManagerService, SimulationBackend
from smartlink.simulation.engine import SimulatedNetwork, SimulationEngine

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "policy"


def _load_cases() -> list[Path]:
    return sorted(FIXTURES.glob("*.json"))


def _build(case: dict):
    sim = SimulationEngine()
    for p in case["profiles"]:
        sim.add_network(
            SimulatedNetwork(
                profile=ConnectionProfile(
                    id=p["id"],
                    name=p["name"],
                    category=ConnectionCategory(p["category"]),
                    priority=p.get("priority", 100),
                    device_type=DeviceType.WIFI,
                    interface=p.get("interface", "wlan0"),
                ),
                download_mbps=18.0,
                upload_mbps=5.0,
                interface=p.get("interface", "wlan0"),
            )
        )
    active = next(p["id"] for p in case["profiles"] if p.get("active"))
    sim.connect(active)
    network = NetworkManagerService(SimulationBackend(sim))
    mon_settings = MonitoringSettings(
        consecutive_low_samples=case["settings"].get("consecutive_low_samples", 3),
        consecutive_recovery_samples=case["settings"].get("consecutive_recovery_samples", 3),
        measurement_stale_after_seconds=case["settings"].get(
            "measurement_stale_after_seconds", 90.0
        ),
    )
    monitor = QualityMonitor(mon_settings, simulation=sim)
    sw = SwitchingSettings(
        min_acceptable_mbps=case["settings"]["min_acceptable_mbps"],
        recovery_threshold_mbps=case["settings"]["recovery_threshold_mbps"],
        preferred_target_mbps=case["settings"]["preferred_target_mbps"],
        cooldown_seconds=case["settings"]["cooldown_seconds"],
    )
    engine = SwitchingEngine(network, monitor, sw)
    eng = case.get("engine") or {}
    engine.paused = bool(eng.get("paused"))
    engine.locked_connection_id = eng.get("locked_connection_id")
    engine._low_streak = dict(eng.get("low_streak") or {})
    engine._recovery_streak = dict(eng.get("recovery_streak") or {})
    if eng.get("force_in_cooldown"):
        engine._last_switch_at = time.monotonic()

    for cid, samples in (case.get("preseed_monitor_history") or {}).items():
        for s in samples:
            monitor.record(
                NetworkMeasurement(
                    connection_id=cid,
                    interface="wlan0",
                    download_mbps=s.get("download_mbps"),
                    reachability=ReachabilityState(s.get("reachability", "ok")),
                    is_capacity_estimate=bool(s.get("is_capacity_estimate", True)),
                )
            )

    measurements = {}
    for cid, s in case["measurements"].items():
        measurements[cid] = NetworkMeasurement(
            connection_id=cid,
            interface="wlan0",
            download_mbps=s.get("download_mbps"),
            latency_ms=s.get("latency_ms"),
            reachability=ReachabilityState(s.get("reachability", "ok")),
            is_capacity_estimate=bool(s.get("is_capacity_estimate", True)),
            is_stale=bool(s.get("is_stale", False)),
        )
        monitor.record(measurements[cid])

    profiles = []
    for p in case["profiles"]:
        profiles.append(
            ConnectionProfile(
                id=p["id"],
                name=p["name"],
                category=ConnectionCategory(p["category"]),
                priority=p.get("priority", 100),
                is_active=bool(p.get("active")),
                interface=p.get("interface", "wlan0"),
            )
        )
    return engine, profiles, measurements


@pytest.mark.parametrize("path", _load_cases(), ids=lambda p: p.stem)
def test_policy_fixture(path: Path):
    case = json.loads(path.read_text(encoding="utf-8"))
    engine, profiles, measurements = _build(case)
    decision = engine.evaluate(profiles, measurements)
    expect = case["expect"]
    assert decision.action == expect["action"], (path.name, decision)
    if "target_id" in expect and expect["target_id"] is not None:
        assert decision.target_id == expect["target_id"], (path.name, decision)
    if expect.get("reason"):
        assert decision.reason is not None
        assert decision.reason.value == expect["reason"], (path.name, decision)
