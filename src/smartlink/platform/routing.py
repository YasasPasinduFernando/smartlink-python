"""Route / VPN / standby-leak inspection (read-only by default).

Never rewrites firewall or VPN policy. Metric changes are dry-run unless
explicitly enabled with live mode and user approval workflow.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DefaultRoute:
    family: str  # ipv4 | ipv6
    interface: str
    gateway: str | None
    metric: int | None
    raw: str


@dataclass(slots=True)
class StandbyLeakReport:
    limited_interface: str | None
    preferred_interface: str | None
    ipv4_defaults: list[DefaultRoute] = field(default_factory=list)
    ipv6_defaults: list[DefaultRoute] = field(default_factory=list)
    vpn_interfaces: list[str] = field(default_factory=list)
    leak_risk_ipv4: bool = False
    leak_risk_ipv6: bool = False
    vpn_active: bool = False
    detail: str = ""
    remediation_dry_run: list[str] = field(default_factory=list)


def _run(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return proc.stdout or ""
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        logger.debug("command failed %s: %s", cmd, exc)
        return ""


def parse_default_routes(ip_output: str, family: str) -> list[DefaultRoute]:
    routes: list[DefaultRoute] = []
    for line in ip_output.splitlines():
        if not line.startswith("default"):
            continue
        iface = None
        gw = None
        metric = None
        m = re.search(r"\bdev\s+(\S+)", line)
        if m:
            iface = m.group(1)
        m = re.search(r"\bvia\s+(\S+)", line)
        if m:
            gw = m.group(1)
        m = re.search(r"\bmetric\s+(\d+)", line)
        if m:
            metric = int(m.group(1))
        if iface:
            routes.append(
                DefaultRoute(family=family, interface=iface, gateway=gw, metric=metric, raw=line)
            )
    return routes


def list_vpn_interfaces() -> list[str]:
    """Detect common VPN/tunnel interfaces present on the system."""
    out = _run(["ip", "-br", "link", "show"])
    found: list[str] = []
    for line in out.splitlines():
        name = line.split()[0] if line.split() else ""
        base = name.split("@", 1)[0]
        if base.startswith(("tun", "tap", "wg", "proton", "nordlynx", "ppp")) or base in {
            "utun",
            "ipsec0",
        }:
            found.append(base)
    return found


def inspect_standby_leak(
    *,
    preferred_interface: str | None,
    limited_interface: str | None,
) -> StandbyLeakReport:
    """
    Read-only check: does a standby limited interface still hold a default route
    that could steal general application traffic (IPv4 or IPv6)?
    """
    v4 = parse_default_routes(_run(["ip", "-4", "route", "show", "default"]), "ipv4")
    v6 = parse_default_routes(_run(["ip", "-6", "route", "show", "default"]), "ipv6")
    vpn = list_vpn_interfaces()
    report = StandbyLeakReport(
        limited_interface=limited_interface,
        preferred_interface=preferred_interface,
        ipv4_defaults=v4,
        ipv6_defaults=v6,
        vpn_interfaces=vpn,
        vpn_active=bool(vpn),
    )

    if report.vpn_active:
        report.detail = (
            "VPN/tunnel interface detected. SmartLink will not alter VPN routing; "
            "automatic switching is advisory only while VPN owns traffic."
        )

    if not limited_interface:
        report.detail = report.detail or "No limited standby interface configured."
        return report

    def _leak(routes: list[DefaultRoute]) -> bool:
        for r in routes:
            if r.interface != limited_interface:
                continue
            # Leak if limited has a default and preferred either missing or worse metric
            if preferred_interface is None:
                return True
            pref = [x for x in routes if x.interface == preferred_interface]
            if not pref:
                return True
            lim_m = r.metric if r.metric is not None else 0
            pref_m = pref[0].metric if pref[0].metric is not None else 0
            # Lower metric wins — leak if limited metric <= preferred
            if lim_m <= pref_m:
                return True
        return False

    report.leak_risk_ipv4 = _leak(v4)
    report.leak_risk_ipv6 = _leak(v6)

    if report.leak_risk_ipv4 or report.leak_risk_ipv6:
        families = []
        if report.leak_risk_ipv4:
            families.append("IPv4")
        if report.leak_risk_ipv6:
            families.append("IPv6")
        report.detail = (
            f"Standby limited interface {limited_interface} may carry {', '.join(families)} "
            "default-route traffic. Raise its NetworkManager route metric above the unlimited "
            "interface, or disconnect it while unused."
        )
        # Dry-run remediation commands only — never executed here
        nmcli = shutil.which("nmcli") or "nmcli"
        report.remediation_dry_run = [
            f"{nmcli} connection modify <LIMITED_CONN> ipv4.route-metric 900",
            f"{nmcli} connection modify <LIMITED_CONN> ipv6.route-metric 900",
            f"{nmcli} connection up <LIMITED_CONN>",
        ]
    elif not report.detail:
        report.detail = "No standby default-route leak detected for limited interface."

    return report


def vpn_owns_default_route() -> bool:
    vpn = set(list_vpn_interfaces())
    if not vpn:
        return False
    for family_flag, family in (("-4", "ipv4"), ("-6", "ipv6")):
        routes = parse_default_routes(_run(["ip", family_flag, "route", "show", "default"]), family)
        if any(r.interface in vpn or r.interface.startswith(tuple(vpn)) for r in routes):
            return True
    return False
