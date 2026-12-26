"""HTTP sampler unit tests with mocks and local servers (no live network mutations)."""

from unittest.mock import MagicMock, patch

from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.sampler import check_captive_portal, sample_http_download


def test_captive_portal_204():
    resp = MagicMock()
    resp.status = 204
    conn = MagicMock()
    conn.getresponse.return_value = resp
    with patch(
        "smartlink.monitoring.sampler._open_bound_connection",
        return_value=(conn, "/generate_204", "connectivitycheck.gstatic.com:80"),
    ):
        assert check_captive_portal() == ReachabilityState.OK


def test_captive_portal_redirect_body():
    resp = MagicMock()
    resp.status = 200
    conn = MagicMock()
    conn.getresponse.return_value = resp
    with patch(
        "smartlink.monitoring.sampler._open_bound_connection",
        return_value=(conn, "/generate_204", "connectivitycheck.gstatic.com:80"),
    ):
        assert check_captive_portal() == ReachabilityState.CAPTIVE_PORTAL


def test_sample_http_download_caps_bytes():
    payload = b"x" * 100_000

    class Resp:
        status = 200

        def read(self, n):
            nonlocal payload
            chunk, payload = payload[:n], payload[n:]
            return chunk

    conn = MagicMock()
    conn.connect_latency_ms = 12.5
    conn.getresponse.return_value = Resp()

    with patch(
        "smartlink.monitoring.sampler._open_bound_connection",
        return_value=(conn, "/__down", "speed.cloudflare.com:443"),
    ):
        result = sample_http_download(max_bytes=50_000)
    assert result.reachability == ReachabilityState.OK
    assert result.bytes_consumed <= 50_000
    assert result.download_mbps is not None
    assert result.download_mbps > 0
