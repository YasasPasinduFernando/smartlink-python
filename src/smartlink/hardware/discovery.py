"""Detect network adapters and hardware capabilities without assuming multi-Wi-Fi."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from smartlink.models.enums import DeviceType, InterfaceCapability
from smartlink.models.network import AdapterInfo

logger = logging.getLogger(__name__)

SYS_CLASS_NET = Path("/sys/class/net")


class HardwareDetector:
    """Inspect sysfs / iproute2 to classify adapters and capabilities."""

    def __init__(self, sys_net: Path | None = None) -> None:
        self.sys_net = sys_net or SYS_CLASS_NET

    def list_adapters(self) -> list[AdapterInfo]:
        adapters: list[AdapterInfo] = []
        if not self.sys_net.exists():
            logger.warning("sysfs net path missing: %s", self.sys_net)
            return adapters

        for entry in sorted(self.sys_net.iterdir()):
            name = entry.name
            if name == "lo":
                adapters.append(
                    AdapterInfo(
                        name=name,
                        device_type=DeviceType.LOOPBACK,
                        is_up=self._is_up(entry),
                    )
                )
                continue

            info = self._classify(entry)
            adapters.append(info)
        return adapters

    def capabilities(self, adapters: list[AdapterInfo] | None = None) -> set[InterfaceCapability]:
        adapters = adapters if adapters is not None else self.list_adapters()
        caps: set[InterfaceCapability] = set()
        wifi = [a for a in adapters if a.supports_wifi or a.device_type in {DeviceType.WIFI, DeviceType.USB_WIFI}]
        if len(wifi) >= 2:
            caps.add(InterfaceCapability.MULTI_WIFI)
        elif len(wifi) == 1:
            caps.add(InterfaceCapability.SINGLE_WIFI)
        if any(a.device_type == DeviceType.ETHERNET for a in adapters):
            caps.add(InterfaceCapability.ETHERNET)
        if any(a.device_type == DeviceType.USB_TETHER for a in adapters):
            caps.add(InterfaceCapability.USB_TETHER)
        if any(a.device_type == DeviceType.MODEM for a in adapters):
            caps.add(InterfaceCapability.MODEM)
        return caps

    def supports_simultaneous_wifi(self, adapters: list[AdapterInfo] | None = None) -> bool:
        """True only when multiple Wi-Fi adapters are present — never assumed."""
        return InterfaceCapability.MULTI_WIFI in self.capabilities(adapters)

    def _classify(self, entry: Path) -> AdapterInfo:
        name = entry.name
        device_type = DeviceType.UNKNOWN
        supports_wifi = False
        is_usb = False
        driver = self._read_driver(entry)
        mac = self._read_text(entry / "address")
        is_up = self._is_up(entry)
        vendor = product = None
        capabilities: dict[str, Any] = {}

        wireless = entry / "wireless"
        phy80211 = entry / "phy80211"
        if wireless.exists() or phy80211.exists():
            supports_wifi = True
            device_type = DeviceType.WIFI
            capabilities["wireless"] = True

        if (entry / "bridge").exists():
            device_type = DeviceType.BRIDGE

        device_link = entry / "device"
        if device_link.exists():
            uevent = self._parse_uevent(device_link / "uevent")
            driver = driver or uevent.get("DRIVER")
            if "usb" in str(device_link.resolve()).lower() or uevent.get("DEVTYPE") == "usb_interface":
                is_usb = True
            vendor = uevent.get("ID_VENDOR_FROM_DATABASE") or uevent.get("PRODUCT")
            product = uevent.get("ID_MODEL_FROM_DATABASE")

        # USB tethering heuristics (rndis/cdc_ether/iphone)
        if is_usb and not supports_wifi:
            if driver in {"rndis_host", "cdc_ether", "ipheth", "cdc_ncm"} or name.startswith(
                ("usb", "enx", "eth")
            ):
                device_type = DeviceType.USB_TETHER
        elif is_usb and supports_wifi:
            device_type = DeviceType.USB_WIFI

        # Wired ethernet (non-USB)
        if (
            device_type == DeviceType.UNKNOWN
            and (entry / "device").exists()
            and not supports_wifi
            and name.startswith(("en", "eth"))
        ):
            device_type = DeviceType.ETHERNET

        if name.startswith("wwan") or driver in {"qmi_wwan", "cdc_mbim"}:
            device_type = DeviceType.MODEM

        return AdapterInfo(
            name=name,
            device_type=device_type,
            mac_address=mac,
            driver=driver,
            is_up=is_up,
            supports_wifi=supports_wifi,
            is_usb=is_usb,
            vendor=vendor,
            product=product,
            capabilities=capabilities,
        )

    def _is_up(self, entry: Path) -> bool:
        operstate = self._read_text(entry / "operstate")
        return operstate in {"up", "unknown"}

    def _read_driver(self, entry: Path) -> str | None:
        driver_link = entry / "device" / "driver"
        if driver_link.exists():
            try:
                return driver_link.resolve().name
            except OSError:
                return None
        return None

    @staticmethod
    def _read_text(path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    @staticmethod
    def _parse_uevent(path: Path) -> dict[str, str]:
        result: dict[str, str] = {}
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return result
        for line in text.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                result[key] = value
        return result


def detect_adapters(sys_net: Path | None = None) -> list[AdapterInfo]:
    return HardwareDetector(sys_net=sys_net).list_adapters()


def parse_ip_link_brief(output: str) -> list[dict[str, str]]:
    """Parse `ip -br link show` output for tests / fallbacks."""
    rows: list[dict[str, str]] = []
    for line in output.splitlines():
        parts = re.split(r"\s+", line.strip())
        if len(parts) < 2:
            continue
        rows.append({"name": parts[0], "state": parts[1], "rest": " ".join(parts[2:])})
    return rows
