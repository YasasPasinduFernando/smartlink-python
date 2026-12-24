"""Hardware discovery tests."""

from __future__ import annotations

from pathlib import Path

from smartlink.hardware.discovery import HardwareDetector, parse_ip_link_brief
from smartlink.models.enums import DeviceType, InterfaceCapability


def _touch(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_detect_single_wifi(tmp_path: Path):
    net = tmp_path / "net"
    wlan = net / "wlan0"
    _touch(wlan / "operstate", "up")
    _touch(wlan / "address", "aa:bb:cc:dd:ee:ff")
    (wlan / "wireless").mkdir(parents=True)
    _touch(wlan / "device" / "uevent", "DRIVER=iwlwifi\n")
    (wlan / "device" / "driver").parent.mkdir(parents=True, exist_ok=True)

    det = HardwareDetector(sys_net=net)
    adapters = det.list_adapters()
    assert len(adapters) == 1
    assert adapters[0].device_type == DeviceType.WIFI
    assert adapters[0].supports_wifi
    assert InterfaceCapability.SINGLE_WIFI in det.capabilities(adapters)
    assert not det.supports_simultaneous_wifi(adapters)


def test_detect_multi_wifi(tmp_path: Path):
    net = tmp_path / "net"
    for name in ("wlan0", "wlan1"):
        w = net / name
        _touch(w / "operstate", "up")
        (w / "wireless").mkdir(parents=True)
    det = HardwareDetector(sys_net=net)
    assert det.supports_simultaneous_wifi()


def test_parse_ip_link_brief():
    out = "wlan0            UP             aa:bb\nusb0             DOWN           cc:dd\n"
    rows = parse_ip_link_brief(out)
    assert rows[0]["name"] == "wlan0"
    assert rows[0]["state"] == "UP"
