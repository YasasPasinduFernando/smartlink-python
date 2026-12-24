"""Shared fixtures — always use simulation; never touch live NetworkManager."""

from __future__ import annotations

from pathlib import Path

import pytest

from smartlink.db.store import Database
from smartlink.engine.switcher import SwitchingEngine
from smartlink.models.settings import SwitchingSettings
from smartlink.monitoring.quality import QualityMonitor
from smartlink.network.manager import NetworkManagerService, SimulationBackend
from smartlink.simulation.engine import demo_scenario


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Database:
    return Database(tmp_path / "test.db")


@pytest.fixture()
def sim():
    return demo_scenario()


@pytest.fixture()
def network(sim):
    return NetworkManagerService(SimulationBackend(sim))


@pytest.fixture()
def monitor(sim):
    return QualityMonitor(simulation=sim)


@pytest.fixture()
def engine(network, monitor):
    settings = SwitchingSettings(cooldown_seconds=0.0)
    return SwitchingEngine(network, monitor, settings)


@pytest.fixture()
def sample_measurements(sim, monitor):
    """Capacity samples for all demo networks."""
    out = {}
    for p in sim.list_connections():
        out[p.id] = monitor.sample_capacity(p.id, p.interface, limited=p.is_limited)
    return out


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMARTLINK_SIMULATION", "1")
    monkeypatch.setenv("SMARTLINK_DRY_RUN", "1")
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "smartlink.db"))
    monkeypatch.setenv("SMARTLINK_CONFIG_DIR", str(tmp_path / "config"))
