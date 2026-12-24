"""Controller startup/shutdown and end-to-end simulated switching."""

from __future__ import annotations

from smartlink.models.settings import AppSettings
from smartlink.simulation.engine import demo_scenario
from smartlink.workers.controller import SmartLinkController


def test_startup_shutdown_once(tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "c.db"))
    settings = AppSettings(simulation_mode=True, dry_run=False)
    ctrl = SmartLinkController(settings, simulation_engine=demo_scenario())
    status = ctrl.monitor_once()
    assert status.simulation is True
    assert status.active_connection is not None
    ctrl.shutdown()
    assert ctrl.state.running is False


def test_auto_fallback_scenario(tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "c2.db"))
    sim = demo_scenario()
    settings = AppSettings(simulation_mode=True, dry_run=False)
    settings.switching.cooldown_seconds = 0.0
    settings.monitoring.consecutive_low_samples = 2
    ctrl = SmartLinkController(settings, simulation_engine=sim)
    ctrl.engine.settings.cooldown_seconds = 0.0

    # Degrade unlimited networks
    sim.set_speed("primary-unlimited", 3.0)
    sim.set_speed("secondary-unlimited", 2.5)

    for _ in range(6):
        ctrl.monitor_once()

    active = sim.get_active()
    assert active is not None
    assert active.id == "limited-5g"

    # Recover unlimited and fail back
    sim.set_speed("primary-unlimited", 16.0)
    settings.monitoring.consecutive_recovery_samples = 2
    ctrl.monitor.settings.consecutive_recovery_samples = 2
    for _ in range(10):
        ctrl.monitor_once()

    active = sim.get_active()
    assert active.id == "primary-unlimited"
    ctrl.shutdown()


def test_single_adapter_note(tmp_path, monkeypatch):
    """Single Wi-Fi adapter configs are supported; switching may interrupt sessions."""
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "c3.db"))
    sim = demo_scenario()
    # Remove usb adapter → still can switch SSIDs on one radio (session interrupt)
    sim.set_adapters([a for a in sim.list_adapters() if a.name == "wlan0"])
    ctrl = SmartLinkController(AppSettings(simulation_mode=True), simulation_engine=sim)
    status = ctrl.refresh_status()
    assert len([a for a in status.adapters if a.supports_wifi or a.name == "wlan0"]) == 1
    ctrl.shutdown()
