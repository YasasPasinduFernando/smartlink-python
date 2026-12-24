"""Adaptive sampling and payload-timing helpers."""

from unittest.mock import MagicMock, patch

from smartlink.models.enums import ReachabilityState
from smartlink.monitoring.sampler import (
    SampleResult,
    adaptive_capacity_sample,
    needs_confirmation_sample,
    sample_http_download,
)


def test_needs_confirmation_near_threshold():
    assert needs_confirmation_sample(6.5)
    assert needs_confirmation_sample(8.0)
    assert not needs_confirmation_sample(2.0)
    assert not needs_confirmation_sample(20.0)
    assert not needs_confirmation_sample(None)


def test_adaptive_skips_confirm_when_limited():
    first = SampleResult(3.0, 20.0, 128_000, ReachabilityState.OK, "first")
    with patch("smartlink.monitoring.sampler.sample_http_download", return_value=first) as mocked:
        result = adaptive_capacity_sample(limited=True)
    assert mocked.call_count == 1
    assert result.bytes_consumed == 128_000


def test_adaptive_confirms_near_threshold():
    first = SampleResult(6.0, 20.0, 128_000, ReachabilityState.OK, "first")
    second = SampleResult(9.0, 18.0, 384_000, ReachabilityState.OK, "second")
    with patch(
        "smartlink.monitoring.sampler.sample_http_download", side_effect=[first, second]
    ) as mocked:
        result = adaptive_capacity_sample(limited=False)
    assert mocked.call_count == 2
    assert result.download_mbps == 6.0  # conservative min
    assert result.bytes_consumed == 128_000 + 384_000


def test_payload_timing_used():
    payload = b"x" * 40_000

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
        sock_cls.return_value = MagicMock()
        result = sample_http_download(max_bytes=40_000)
    assert result.download_mbps is not None
    assert result.payload_mbps is not None
    assert "payload-timed" in result.notes
