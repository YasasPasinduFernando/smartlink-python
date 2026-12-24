"""Usage tracker persistence and reset handling."""

from pathlib import Path

from smartlink.data.usage_tracker import UsageTracker


def test_delta_and_persistence(tmp_path: Path, monkeypatch):
    state = tmp_path / "counters.json"
    values = {"wlan0": (1000, 200)}

    def fake_read(interface: str):
        return values[interface]

    monkeypatch.setattr(UsageTracker, "read_counters", staticmethod(fake_read))
    t1 = UsageTracker(state)
    d0 = t1.poll("wlan0")
    assert d0 is not None
    assert d0.rx_delta == 0

    values["wlan0"] = (5000, 700)
    t2 = UsageTracker(state)
    d1 = t2.poll("wlan0")
    assert d1 is not None
    assert d1.rx_delta == 4000
    assert d1.tx_delta == 500


def test_counter_reset(tmp_path: Path, monkeypatch):
    state = tmp_path / "counters.json"
    values = {"wlan0": (9000, 9000)}
    monkeypatch.setattr(
        UsageTracker, "read_counters", staticmethod(lambda iface: values[iface])
    )
    t = UsageTracker(state)
    t.poll("wlan0")
    values["wlan0"] = (100, 50)  # reset
    d = t.poll("wlan0")
    assert d is not None
    assert d.rx_delta == 0
    assert d.tx_delta == 0
