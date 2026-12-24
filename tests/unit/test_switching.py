"""Intelligent switching engine behaviour."""

from __future__ import annotations

from smartlink.models.enums import SwitchReason
from smartlink.monitoring.quality import QualityMonitor


def _measure_all(sim, monitor: QualityMonitor):
    out = {}
    for p in sim.list_connections():
        out[p.id] = monitor.sample_capacity(p.id, p.interface, limited=p.is_limited)
    return out


def test_prefer_unlimited_when_acceptable(engine, sim, monitor):
    # Primary Unlimited 18 Mbps is active and above 7 Mbps
    decision = engine.evaluate(sim.list_connections(), _measure_all(sim, monitor))
    assert decision.action == "stay"
    assert "acceptable" in decision.detail


def test_low_speed_switches_to_other_unlimited(engine, sim, monitor):
    sim.set_speed("primary-unlimited", 4.0)
    # Need consecutive low samples
    profiles = sim.list_connections()
    for _ in range(3):
        m = _measure_all(sim, monitor)
        decision = engine.evaluate(profiles, m)
    assert decision.action == "switch"
    assert decision.target_id == "secondary-unlimited"
    assert decision.reason == SwitchReason.LOW_SPEED


def test_fallback_to_limited_5g(engine, sim, monitor):
    sim.set_speed("primary-unlimited", 3.0)
    sim.set_speed("secondary-unlimited", 2.0)
    profiles = sim.list_connections()
    decision = None
    for _ in range(4):
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    assert decision is not None
    assert decision.action == "switch"
    assert decision.target_id == "limited-5g"
    assert decision.reason == SwitchReason.FALLBACK_LIMITED


def test_failback_to_unlimited_when_recovered(engine, sim, monitor):
    # Start on limited
    assert sim.connect("limited-5g")
    sim.set_speed("primary-unlimited", 15.0)
    profiles = sim.list_connections()
    decision = None
    for _ in range(5):
        # Build recovery history
        _measure_all(sim, monitor)
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    assert decision is not None
    assert decision.action == "switch"
    assert decision.target_id == "primary-unlimited"
    assert decision.reason == SwitchReason.FAILBACK_UNLIMITED


def test_connectivity_loss_accelerated_failover(engine, sim, monitor):
    sim.set_online("primary-unlimited", False)
    m = _measure_all(sim, monitor)
    decision = engine.evaluate(sim.list_connections(), m)
    assert decision.action == "switch"
    assert decision.reason == SwitchReason.CONNECTIVITY_LOSS
    assert decision.target_id in {"secondary-unlimited", "limited-5g"}


def test_cooldown_prevents_thrashing(engine, sim, monitor):
    engine.settings.cooldown_seconds = 60.0
    engine._last_switch_at = __import__("time").monotonic()
    sim.set_speed("primary-unlimited", 3.0)
    sim.set_speed("secondary-unlimited", 2.0)
    profiles = sim.list_connections()
    for _ in range(4):
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    assert decision.action == "stay" or decision.target_id is None or decision.action == "stay"


def test_hysteresis_band_avoids_flip_flop(engine, sim, monitor):
    # Between min (7) and recovery (10) should clear low streak without switching away immediately
    sim.set_speed("primary-unlimited", 8.5)
    profiles = sim.list_connections()
    for _ in range(3):
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    assert decision.action == "stay"


def test_pause_and_lock(engine, sim, monitor):
    engine.pause()
    d = engine.evaluate(sim.list_connections(), _measure_all(sim, monitor))
    assert d.action == "pause"
    engine.resume()
    engine.lock("limited-5g")
    d = engine.evaluate(sim.list_connections(), _measure_all(sim, monitor))
    assert d.action == "switch"
    assert d.target_id == "limited-5g"
    assert d.reason == SwitchReason.MANUAL


def test_failed_switch_rollback(network, sim, monitor, engine):
    sim.force_switch_failure("secondary-unlimited", True)
    sim.set_speed("primary-unlimited", 2.0)
    profiles = sim.list_connections()
    for _ in range(4):
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    assert decision.action == "switch"
    assert decision.target_id == "secondary-unlimited"
    event = engine.apply_decision(decision)
    assert event is not None
    assert event.success is False
    assert event.rolled_back is True
    assert sim.get_active().id == "primary-unlimited"


def test_apply_successful_switch(engine, sim, monitor):
    sim.set_speed("primary-unlimited", 2.0)
    profiles = sim.list_connections()
    decision = None
    for _ in range(4):
        decision = engine.evaluate(profiles, _measure_all(sim, monitor))
    event = engine.apply_decision(decision)
    assert event is not None
    assert event.success is True
    assert sim.get_active().id == decision.target_id
