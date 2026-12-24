"""Capped HTTP capacity sampler and captive-portal checks.

Phase B finding: wall-clock timing of small downloads includes TLS/TCP setup
(~0.5–1.2 s on this laptop) and underestimates Mbps. Capacity uses payload-only
timing (first byte → last byte). Near the 7 Mbps threshold, a second sample
is taken unless the active link is limited.
"""

from __future__ import annotations

import contextlib
import logging
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from smartlink import __version__
from smartlink.models.enums import ReachabilityState

logger = logging.getLogger(__name__)

DEFAULT_CAPACITY_URL = "https://speed.cloudflare.com/__down?bytes=2000000"
DEFAULT_CAPTIVE_URL = "http://connectivitycheck.gstatic.com/generate_204"
_ALLOWED_SCHEMES = {"http", "https"}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Stop on HTTP 3xx responses so captive portal redirects are detected directly."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def _validate_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.hostname:
        raise ValueError(f"Unsupported probe URL scheme or host: {url!r}")
    return url


@dataclass(slots=True)
class SampleResult:
    download_mbps: float | None
    latency_ms: float | None
    bytes_consumed: int
    reachability: ReachabilityState
    notes: str = ""
    wall_mbps: float | None = None
    payload_mbps: float | None = None
    setup_ms: float | None = None


def check_captive_portal(
    *,
    interface: str | None = None,
    url: str = DEFAULT_CAPTIVE_URL,
    timeout: float = 3.0,
) -> ReachabilityState:
    """Detect captive portals via generate_204-style endpoints without following redirects."""
    _ = interface
    try:
        _validate_http_url(url)
        opener = urllib.request.build_opener(_NoRedirectHandler())
        req = urllib.request.Request(
            url, method="GET", headers={"User-Agent": f"SmartLink/{__version__}"}
        )
        with opener.open(req, timeout=timeout) as resp:  # nosec B310
            code = getattr(resp, "status", None) or resp.getcode()
            if code == 204:
                return ReachabilityState.OK
            if code in {200, 301, 302, 303, 307, 308}:
                return ReachabilityState.CAPTIVE_PORTAL
            return ReachabilityState.UNKNOWN
    except ValueError:
        return ReachabilityState.UNKNOWN
    except urllib.error.HTTPError as exc:
        if exc.code == 204:
            return ReachabilityState.OK
        if exc.code in {200, 301, 302, 303, 307, 308}:
            return ReachabilityState.CAPTIVE_PORTAL
        return ReachabilityState.UNKNOWN
    except TimeoutError:
        return ReachabilityState.TIMEOUT
    except OSError as exc:
        msg = str(exc).lower()
        if "name or service" in msg or "nodename" in msg:
            return ReachabilityState.DNS_FAILURE
        return ReachabilityState.NO_ROUTE


def _preflight_latency(url: str, interface: str | None, timeout: float) -> float | None:
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "speed.cloudflare.com"
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        if interface:
            with contextlib.suppress(OSError):
                sock.setsockopt(
                    socket.SOL_SOCKET,
                    getattr(socket, "SO_BINDTODEVICE", 25),
                    interface.encode() + b"\0",
                )
        t0 = time.perf_counter()
        sock.connect((host, port))
        latency_ms = (time.perf_counter() - t0) * 1000.0
        sock.close()
        return latency_ms
    except OSError:
        return None


def sample_http_download(
    *,
    max_bytes: int = 128_000,
    url: str = DEFAULT_CAPACITY_URL,
    interface: str | None = None,
    timeout: float = 12.0,
) -> SampleResult:
    """Download at most `max_bytes`. Capacity Mbps uses payload-only timing."""
    try:
        _validate_http_url(url)
    except ValueError as exc:
        return SampleResult(None, None, 0, ReachabilityState.UNKNOWN, str(exc))
    max_bytes = max(16_384, int(max_bytes))
    headers = {
        "User-Agent": f"SmartLink/{__version__}",
        "Range": f"bytes=0-{max_bytes - 1}",
    }
    req = urllib.request.Request(url, headers=headers, method="GET")
    start = time.perf_counter()
    first_byte: float | None = None
    consumed = 0
    try:
        latency_ms = _preflight_latency(url, interface, timeout)
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
            while consumed < max_bytes:
                chunk = resp.read(min(32_768, max_bytes - consumed))
                if not chunk:
                    break
                if first_byte is None:
                    first_byte = time.perf_counter()
                consumed += len(chunk)
        end = time.perf_counter()
        wall = max(end - start, 1e-6)
        wall_mbps = (consumed * 8) / wall / 1_000_000
        setup_ms = ((first_byte - start) * 1000.0) if first_byte else None
        if first_byte is not None and consumed > 0:
            payload_dt = max(end - first_byte, 1e-4)
            payload_mbps = (consumed * 8) / payload_dt / 1_000_000
        else:
            payload_mbps = wall_mbps
        # Prefer payload timing; never report 0 if bytes arrived.
        mbps = payload_mbps if payload_mbps and payload_mbps > 0 else wall_mbps
        return SampleResult(
            download_mbps=round(mbps, 3),
            latency_ms=latency_ms,
            bytes_consumed=consumed,
            reachability=ReachabilityState.OK,
            notes=(
                f"payload-timed HTTP sample capped at {max_bytes} bytes; "
                f"wall={wall_mbps:.2f} Mbps setup={setup_ms:.0f}ms"
                if setup_ms is not None
                else f"http sample capped at {max_bytes} bytes"
            ),
            wall_mbps=round(wall_mbps, 3),
            payload_mbps=round(payload_mbps, 3) if payload_mbps is not None else None,
            setup_ms=round(setup_ms, 1) if setup_ms is not None else None,
        )
    except TimeoutError:
        return SampleResult(None, None, consumed, ReachabilityState.TIMEOUT, "timeout")
    except urllib.error.URLError as exc:
        reason = str(exc.reason).lower() if getattr(exc, "reason", None) else str(exc).lower()
        if "name or service" in reason or "nodename" in reason:
            state = ReachabilityState.DNS_FAILURE
        else:
            state = ReachabilityState.NO_ROUTE
        return SampleResult(None, None, consumed, state, reason)
    except OSError as exc:
        return SampleResult(None, None, consumed, ReachabilityState.NO_ROUTE, str(exc))


def needs_confirmation_sample(
    mbps: float | None,
    *,
    min_mbps: float = 7.0,
    recovery_mbps: float = 10.0,
) -> bool:
    """True when the first sample sits near the decision thresholds."""
    if mbps is None:
        return False
    low = max(0.5, min_mbps - 3.0)
    high = recovery_mbps + 4.0
    return low <= mbps <= high


def adaptive_capacity_sample(
    *,
    max_bytes: int = 128_000,
    confirm_bytes: int = 384_000,
    interface: str | None = None,
    limited: bool = False,
    min_mbps: float = 7.0,
    recovery_mbps: float = 10.0,
) -> SampleResult:
    """
    First sample at `max_bytes`. If the result is near 7/10 Mbps thresholds and
    the link is not limited, take one confirmation sample capped at confirm_bytes.
    """
    first = sample_http_download(max_bytes=max_bytes, interface=interface)
    if limited or not needs_confirmation_sample(
        first.download_mbps, min_mbps=min_mbps, recovery_mbps=recovery_mbps
    ):
        first.notes += "; adaptive: single sample"
        return first
    second = sample_http_download(max_bytes=confirm_bytes, interface=interface)
    # Conservative: use the lower of the two so we do not over-claim capacity.
    speeds = [s for s in (first.download_mbps, second.download_mbps) if s is not None]
    chosen = min(speeds) if speeds else None
    return SampleResult(
        download_mbps=round(chosen, 3) if chosen is not None else None,
        latency_ms=second.latency_ms or first.latency_ms,
        bytes_consumed=first.bytes_consumed + second.bytes_consumed,
        reachability=second.reachability
        if second.reachability != ReachabilityState.OK
        else first.reachability,
        notes=(
            f"adaptive confirm: first={first.download_mbps} second={second.download_mbps} "
            f"chosen={chosen}; bytes={first.bytes_consumed + second.bytes_consumed}"
        ),
        wall_mbps=second.wall_mbps,
        payload_mbps=chosen,
        setup_ms=second.setup_ms,
    )
