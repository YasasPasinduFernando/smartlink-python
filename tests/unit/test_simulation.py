"""Simulation engine and network discovery via sim backend."""

from smartlink.network.manager import SimulationBackend
from smartlink.simulation.engine import demo_scenario


def test_demo_networks_present():
    sim = demo_scenario()
    names = {p.name for p in sim.list_connections()}
    assert "Primary Unlimited" in names
    assert "Secondary Unlimited Wi-Fi" in names
    assert "Limited 5G" in names
    assert sim.get_active().id == "primary-unlimited"
    assert sim.measure("primary-unlimited").download_mbps == 18.0
    assert sim.measure("limited-5g").download_mbps == 150.0


def test_dynamic_speed_change():
    sim = demo_scenario()
    sim.set_speed("primary-unlimited", 5.0)
    assert sim.measure("primary-unlimited").download_mbps == 5.0


def test_scheduled_script():
    sim = demo_scenario()

    def drop(engine):
        engine.set_speed("primary-unlimited", 3.0)

    sim.schedule(2, drop)
    sim.tick(2)
    assert sim.measure("primary-unlimited").download_mbps == 3.0


def test_simulation_backend_discovery():
    sim = demo_scenario()
    backend = SimulationBackend(sim)
    adapters = backend.list_adapters()
    assert any(a.name == "wlan0" for a in adapters)
    assert any(a.name == "usb0" for a in adapters)
    assert backend.get_active().name == "Primary Unlimited"
    assert backend.connect("limited-5g")
    assert backend.get_active().id == "limited-5g"
