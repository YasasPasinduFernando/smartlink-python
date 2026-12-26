"""Regression tests for strict SO_BINDTODEVICE interface binding.

Bug reported by Yash Parmar against Python v0.4.2-beta.1:
throughput probes previously ran over unbound sockets after preflight binding
silently swallowed OSError, allowing nonexistent or standby interfaces to
receive the active hotspot's speed score while consuming metered data.
"""

from __future__ import annotations

import errno
import shlex
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.policy import can_capacity_probe
from smartlink.monitoring.quality import QualityMonitor
from smartlink.monitoring.sampler import (
    check_captive_portal,
    connect_bound_socket,
    sample_http_download,
    validate_interface,
)


def _start_mock_server(bind_host: str, *, redirect_download: bool = False):
    hits = {"download": 0, "captive": 0, "redirect_target": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/generate_204"):
                hits["captive"] += 1
                self.send_response(204)
                self.end_headers()
                return
            if self.path.startswith("/login"):
                hits["redirect_target"] += 1
                self.send_response(200)
                self.end_headers()
                return
            hits["download"] += 1
            if redirect_download:
                self.send_response(302)
                self.send_header("Location", "/login")
                self.end_headers()
                return
            data = b"x" * 262_144
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    srv = ThreadingHTTPServer((bind_host, 0), Handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, port, hits


def test_validate_interface_rejects_invalid_down_and_no_carrier(tmp_path: Path) -> None:
    for bad in ("", ".", "..", "bad/name", "this_ifname_is_too_long", "wl\x00n0"):
        ok, _ = validate_interface(bad, sys_net=tmp_path)
        assert not ok

    # Missing interface
    ok, msg = validate_interface("nonexistent0", sys_net=tmp_path)
    assert not ok
    assert "does not exist" in msg

    # Down interface (IFF_UP unset)
    down = tmp_path / "wlan0"
    down.mkdir()
    (down / "flags").write_text("0x1002\n", encoding="utf-8")
    (down / "operstate").write_text("down\n", encoding="utf-8")
    ok, msg = validate_interface("wlan0", sys_net=tmp_path)
    assert not ok
    assert "down" in msg

    # UP but no carrier (disconnected cable/radio)
    nocarr = tmp_path / "eth0"
    nocarr.mkdir()
    (nocarr / "flags").write_text("0x1003\n", encoding="utf-8")
    (nocarr / "operstate").write_text("up\n", encoding="utf-8")
    (nocarr / "carrier").write_text("0\n", encoding="utf-8")
    ok, msg = validate_interface("eth0", sys_net=tmp_path)
    assert not ok
    assert "no carrier" in msg

    # UP with carrier -> allowed
    up = tmp_path / "usb0"
    up.mkdir()
    (up / "flags").write_text("0x1003\n", encoding="utf-8")
    (up / "operstate").write_text("up\n", encoding="utf-8")
    (up / "carrier").write_text("1\n", encoding="utf-8")
    ok, msg = validate_interface("usb0", sys_net=tmp_path)
    assert ok
    assert msg == ""


def test_nonexistent_interface_fails_closed_with_zero_server_hits() -> None:
    srv, port, hits = _start_mock_server("127.0.0.1")
    try:
        r = sample_http_download(
            url=f"http://127.0.0.1:{port}/__down",
            interface="nonexistent0",
            max_bytes=128_000,
            timeout=2.0,
        )
        assert r.reachability == ReachabilityState.NO_ROUTE
        assert r.download_mbps is None
        assert r.bytes_consumed == 0
        assert "does not exist" in r.notes

        c = check_captive_portal(
            url=f"http://127.0.0.1:{port}/generate_204",
            interface="nonexistent0",
            timeout=2.0,
        )
        assert c == ReachabilityState.NO_ROUTE

        q = QualityMonitor().probe_reachability(
            "conn-1", interface="nonexistent0", host="127.0.0.1", port=port, timeout=2.0
        )
        assert q.reachability == ReachabilityState.NO_ROUTE
        assert q.latency_ms is None
        assert hits == {"download": 0, "captive": 0, "redirect_target": 0}
    finally:
        srv.shutdown()
        srv.server_close()


def test_eperm_bind_error_never_falls_back_unbound() -> None:
    srv, port, hits = _start_mock_server("127.0.0.1")
    try:
        with (
            patch("smartlink.monitoring.sampler.validate_interface", return_value=(True, "")),
            patch("socket.socket.setsockopt", side_effect=OSError(errno.EPERM, "Operation not permitted")),
        ):
            r = sample_http_download(
                url=f"http://127.0.0.1:{port}/__down",
                interface="wlan0",
                max_bytes=128_000,
                timeout=2.0,
            )
            assert r.reachability == ReachabilityState.NO_ROUTE
            assert r.download_mbps is None
            assert r.bytes_consumed == 0
            assert "cannot bind" in r.notes
            with pytest.raises(OSError, match="cannot bind"):
                connect_bound_socket("127.0.0.1", port, interface="wlan0", timeout=2.0)
        assert hits["download"] == 0
    finally:
        srv.shutdown()
        srv.server_close()


def test_capacity_probe_refuses_redirects_and_missing_interface() -> None:
    srv, port, hits = _start_mock_server("127.0.0.1", redirect_download=True)
    try:
        r = sample_http_download(url=f"http://127.0.0.1:{port}/__down", timeout=2.0)
        assert r.reachability == ReachabilityState.CAPTIVE_PORTAL
        assert r.download_mbps is None
        assert r.bytes_consumed == 0
        assert hits["redirect_target"] == 0
    finally:
        srv.shutdown()
        srv.server_close()

    # Live QualityMonitor.sample_capacity must refuse unbound probe without interface
    m = QualityMonitor().sample_capacity("conn-unbound", interface=None, limited=False)
    assert m.reachability == ReachabilityState.NO_ROUTE
    assert m.download_mbps is None
    assert m.bytes_consumed_by_test == 0

    # policy.can_capacity_probe refuses profile with no interface outside simulation
    from smartlink.models.network import ConnectionProfile

    p_active = ConnectionProfile(id="a", name="Active", interface="usb0", is_active=True)
    p_no_if = ConnectionProfile(id="b", name="NoIface", interface=None, is_active=False)
    assert not can_capacity_probe(p_no_if, active=p_active, simulation=False, multi_interface=True)


def test_sample_capacity_skips_when_captive_or_error() -> None:
    mon = QualityMonitor()
    with (
        patch("smartlink.monitoring.quality.validate_interface", return_value=(True, "")),
        patch("smartlink.monitoring.quality.check_captive_portal", return_value=ReachabilityState.NO_ROUTE),
        patch("smartlink.monitoring.quality.adaptive_capacity_sample") as mock_cap,
    ):
        m = mon.sample_capacity("conn-1", interface="wlan0", limited=False)
    assert m.reachability == ReachabilityState.NO_ROUTE
    assert m.bytes_consumed_by_test == 0
    assert not m.is_capacity_estimate
    mock_cap.assert_not_called()


def test_isolated_netns_hotspot_standby_ipv4_ipv6_and_vpn() -> None:
    """Real Linux netns test verifying zero cross-interface leakage and IPv4/IPv6/VPN."""
    if not shutil.which("unshare") or not shutil.which("ip"):
        pytest.skip("unshare/ip not available")

    check = subprocess.run(
        ["unshare", "-r", "-n", "true"], capture_output=True, check=False
    )
    if check.returncode != 0:
        pytest.skip("unprivileged user+net namespaces unavailable")

    import sys

    script = r"""
import socket, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.quality import QualityMonitor
from smartlink.monitoring.sampler import check_captive_portal, sample_http_download
from smartlink.platform.routing import vpn_owns_default_route

hits = {"download": 0, "captive": 0}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/generate_204"):
            hits["captive"] += 1
            self.send_response(204)
            self.end_headers()
            return
        hits["download"] += 1
        data = b"x" * 262_144
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def log_message(self, *a): pass

class V6Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6

# Hotspot IPv4 server
s4 = ThreadingHTTPServer(("198.51.100.1", 18080), H)
threading.Thread(target=s4.serve_forever, daemon=True).start()
# Loopback IPv4 + IPv6 servers (to verify valid bound probes succeed for both families)
sl4 = ThreadingHTTPServer(("127.0.0.1", 18081), H)
threading.Thread(target=sl4.serve_forever, daemon=True).start()
sl6 = V6Server(("::1", 18082), H)
threading.Thread(target=sl6.serve_forever, daemon=True).start()

# 1. Standby Wi-Fi, down Wi-Fi, and nonexistent interface MUST NOT hit hotspot server (0 bytes leaked!)
for bad_iface in ("nonexistent0", "wifi_standby0", "wifi_down0"):
    r = sample_http_download(url="http://198.51.100.1:18080/__down", interface=bad_iface, max_bytes=128_000, timeout=1.2)
    assert r.reachability in (ReachabilityState.NO_ROUTE, ReachabilityState.TIMEOUT), (bad_iface, r)
    assert r.download_mbps is None and r.bytes_consumed == 0, (bad_iface, r)
    c = check_captive_portal(url="http://198.51.100.1:18080/generate_204", interface=bad_iface, timeout=1.2)
    assert c in (ReachabilityState.NO_ROUTE, ReachabilityState.TIMEOUT), (bad_iface, c)
    q = QualityMonitor().probe_reachability("t", interface=bad_iface, host="198.51.100.1", port=18080, timeout=1.2)
    assert q.reachability in (ReachabilityState.NO_ROUTE, ReachabilityState.TIMEOUT) and q.latency_ms is None, (bad_iface, q)

assert hits == {"download": 0, "captive": 0}, f"LEAKED TO HOTSPOT: {hits}"

# 2. Metered link with minimize_tests_on_limited skips capacity download
m_lim = QualityMonitor().sample_capacity("hotspot", interface="hotspot0", limited=True)
assert not m_lim.is_capacity_estimate and m_lim.bytes_consumed_by_test == 0

# 3. Valid bound IPv4 & IPv6 probes on `lo` succeed with exact 128,000 B cap
r4 = sample_http_download(url="http://127.0.0.1:18081/__down", interface="lo", max_bytes=128_000, timeout=2.0)
assert r4.reachability == ReachabilityState.OK and r4.bytes_consumed == 128_000 and r4.download_mbps, r4
r6 = sample_http_download(url="http://[::1]:18082/__down", interface="lo", max_bytes=128_000, timeout=2.0)
assert r6.reachability == ReachabilityState.OK and r6.bytes_consumed == 128_000 and r6.download_mbps, r6
assert check_captive_portal(url="http://[::1]:18082/generate_204", interface="lo", timeout=2.0) == ReachabilityState.OK

# 4. VPN default route detected (wg0)
assert vpn_owns_default_route() is True

s4.shutdown(); s4.server_close()
sl4.shutdown(); sl4.server_close()
sl6.shutdown(); sl6.server_close()
print("NETNS_PYTHON_PASS")
"""
    cmd = [
        "unshare",
        "-r",
        "-n",
        "bash",
        "-c",
        (
            "set -euo pipefail; "
            "ip link set lo up; "
            "ip link add hotspot0 type veth peer name hotspot_peer; "
            "ip addr add 198.51.100.1/24 dev hotspot0; "
            "ip link set hotspot0 up; ip link set hotspot_peer up; "
            "ip link add wifi_standby0 type dummy; ip link set wifi_standby0 up; "
            "ip link add wifi_down0 type dummy; "
            "ip link add wg0 type dummy; ip link set wg0 up; "
            "ip route add default dev wg0; "
            f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
        ),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "NETNS_PYTHON_PASS" in proc.stdout
