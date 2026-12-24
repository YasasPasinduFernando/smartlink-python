"""HTTP sampler unit tests with mocks (no live network mutations)."""

from unittest.mock import MagicMock, patch

from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.sampler import check_captive_portal, sample_http_download


def test_captive_portal_204():
    resp = MagicMock()
    resp.status = 204
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    opener = MagicMock()
    opener.open.return_value = resp
    with patch("smartlink.monitoring.sampler.urllib.request.build_opener", return_value=opener):
        assert check_captive_portal() == ReachabilityState.OK


def test_captive_portal_redirect_body():
    resp = MagicMock()
    resp.status = 200
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    opener = MagicMock()
    opener.open.return_value = resp
    with patch("smartlink.monitoring.sampler.urllib.request.build_opener", return_value=opener):
        assert check_captive_portal() == ReachabilityState.CAPTIVE_PORTAL


def test_sample_http_download_caps_bytes():
    payload = b"x" * 100_000

    class Resp:
        def read(self, n):
            nonlocal payload
            chunk, payload = payload[:n], payload[n:]
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with (
        patch("smartlink.monitoring.sampler.socket.socket") as sock_cls,
        patch("smartlink.monitoring.sampler.urllib.request.urlopen", return_value=Resp()),
    ):
        sock = MagicMock()
        sock_cls.return_value = sock
        result = sample_http_download(max_bytes=50_000)
    assert result.reachability == ReachabilityState.OK
    assert result.bytes_consumed <= 50_000
    assert result.download_mbps is not None
    assert result.download_mbps > 0
