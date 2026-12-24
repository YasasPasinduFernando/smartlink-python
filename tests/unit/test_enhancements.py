"""Regression tests for SmartLink v0.4.1b1 security & correctness fixes."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from smartlink.engine.switcher import SwitchingEngine
from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.quality import QualityMonitor
from smartlink.monitoring.sampler import check_captive_portal, sample_http_download
from smartlink.network.manager import NetworkManagerService, NmcliBackend, SimulationBackend
from smartlink.network.nmcli import CommandResult
from smartlink.simulation.engine import demo_scenario


def test_sampler_rejects_non_http_schemes() -> None:
    assert check_captive_portal(url="file:///etc/passwd") == ReachabilityState.UNKNOWN
    res = sample_http_download(url="file:///etc/passwd")
    assert res.reachability == ReachabilityState.UNKNOWN
    assert res.bytes_consumed == 0
    assert res.download_mbps is None


def test_captive_portal_detects_redirect_without_following() -> None:
    followed = {"login_hit": False}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/generate_204":
                self.send_response(302)
                self.send_header("Location", "/login")
                self.end_headers()
            else:
                followed["login_hit"] = True
                self.send_response(204)
                self.end_headers()

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    try:
        state = check_captive_portal(url=f"http://127.0.0.1:{port}/generate_204", timeout=2.0)
        assert state == ReachabilityState.CAPTIVE_PORTAL
        assert not followed["login_hit"]
    finally:
        server.server_close()


def test_captive_portal_returns_ok_on_204() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(204)
            self.end_headers()

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    try:
        state = check_captive_portal(url=f"http://127.0.0.1:{port}/generate_204", timeout=2.0)
        assert state == ReachabilityState.OK
    finally:
        server.server_close()


def test_fresh_boot_has_no_false_cooldown() -> None:
    sim = demo_scenario()
    engine = SwitchingEngine(NetworkManagerService(SimulationBackend(sim)), QualityMonitor())
    assert engine.in_cooldown(now=1.0) is False


def test_nmcli_connection_metered_mapping() -> None:
    backend = NmcliBackend()
    for val, expected in [
        ("yes", True),
        ("1", True),
        ("guess-yes", True),
        ("3", True),
        ("no", False),
        ("2", False),
        ("unknown", False),
        ("0", False),
    ]:
        with patch(
            "smartlink.network.manager.run_nmcli",
            return_value=CommandResult(0, f"{val}\n", ""),
        ):
            assert backend._connection_metered("00000000-0000-0000-0000-000000000001") is expected
