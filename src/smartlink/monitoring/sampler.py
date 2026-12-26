"""Capped HTTP capacity sampler and captive-portal checks.

Design notes:
- Phase B finding: wall-clock timing of small downloads includes TLS/TCP setup
  and underestimates Mbps. Capacity uses payload-only timing (first byte -> last byte).
- Strict interface binding: whenever `interface` is provided, every TCP/HTTP/HTTPS
  probe validates the interface via sysfs and binds the socket with `SO_BINDTODEVICE`.
  If the interface is missing, down, has no carrier, or binding fails, the probe
  **fails closed** with 0 bytes consumed and never falls back to another route.
  (Reported by Yash Parmar against v0.4.2-beta.1.)
- Redirects are never followed during captive-portal or capacity probes.
- DNS note: hostname resolution uses the OS resolver; pass IP literals when strict
  per-interface DNS isolation is required.
"""

from __future__ import annotations

import errno
import fcntl
import http.client
import logging
import socket
import ssl
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from smartlink import __version__
from smartlink.models.enums import ReachabilityState

logger = logging.getLogger(__name__)

DEFAULT_CAPACITY_URL = "https://speed.cloudflare.com/__down?bytes=2000000"
DEFAULT_CAPTIVE_URL = "http://connectivitycheck.gstatic.com/generate_204"
_ALLOWED_SCHEMES = {"http", "https"}
_REDIRECT_CODES = {301, 302, 303, 307, 308}
_SO_BINDTODEVICE = getattr(socket, "SO_BINDTODEVICE", 25)
_SIOCGIFFLAGS = 0x8913
_IFF_UP = 0x1
_IFF_RUNNING = 0x40
_SYS_CLASS_NET = Path("/sys/class/net")


def _validate_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.hostname:
        raise ValueError(f"Unsupported probe URL scheme or host: {url!r}")
    return url


def _is_valid_ifname(interface: str) -> bool:
    if not interface or interface in {".", ".."}:
        return False
    try:
        raw = interface.encode("ascii")
    except UnicodeEncodeError:
        return False
    if len(raw) >= 16:  # Linux IFNAMSIZ is 16 including NUL terminator
        return False
    return all(33 <= b <= 126 and b != ord("/") for b in raw)


def validate_interface(
    interface: str,
    *,
    sys_net: Path = _SYS_CLASS_NET,
) -> tuple[bool, str]:
    """Validate that a Linux network interface exists, is UP, and has carrier.

    Uses `socket.if_nametoindex()` for the live kernel network namespace when
    checking the default `/sys/class/net`, and checks sysfs `flags`/`operstate`/
    `carrier` only when `ifindex` matches (avoids stale host `/sys` inside an
    unmounted network namespace).
    """
    if not _is_valid_ifname(interface):
        return False, f"invalid interface name: {interface!r}"
    if_dir = sys_net / interface
    if sys_net == _SYS_CLASS_NET:
        try:
            kernel_ifindex = socket.if_nametoindex(interface)
        except OSError:
            return False, f"interface '{interface}' does not exist"
        check_sysfs = False
        if if_dir.exists():
            try:
                sysfs_ifindex = int((if_dir / "ifindex").read_text(encoding="utf-8").strip())
                check_sysfs = sysfs_ifindex == kernel_ifindex
            except (OSError, ValueError):
                check_sysfs = False
    else:
        if not if_dir.exists():
            return False, f"interface '{interface}' does not exist"
        check_sysfs = True

    if not check_sysfs:
        # Unmounted network namespace: query flags directly from the kernel.
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ctrl:
                ifreq = struct.pack("16sH14x", interface.encode("ascii"), 0)
                res = fcntl.ioctl(ctrl.fileno(), _SIOCGIFFLAGS, ifreq)
                flags_val = struct.unpack("16sH14x", res)[1]
                if not (flags_val & _IFF_UP):
                    return False, f"interface '{interface}' is down (IFF_UP not set)"
                if not (flags_val & _IFF_RUNNING):
                    return False, f"interface '{interface}' has no carrier (disconnected)"
        except OSError:
            pass

    if check_sysfs:
        flags_path = if_dir / "flags"
        try:
            flags_val = int(flags_path.read_text(encoding="utf-8").strip(), 0)
            if not (flags_val & _IFF_UP):
                return False, f"interface '{interface}' is down (IFF_UP not set)"
        except (OSError, ValueError):
            pass
        operstate_path = if_dir / "operstate"
        try:
            operstate = operstate_path.read_text(encoding="utf-8").strip().lower()
            if operstate not in {"up", "unknown"}:
                return False, f"interface '{interface}' is not up (operstate={operstate})"
        except OSError:
            pass
        carrier_path = if_dir / "carrier"
        try:
            carrier = carrier_path.read_text(encoding="utf-8").strip()
            if carrier == "0":
                return False, f"interface '{interface}' has no carrier (disconnected)"
        except OSError:
            # Some virtual/tunnel interfaces do not expose readable carrier
            pass
    return True, ""


def connect_bound_socket(
    host: str,
    port: int,
    *,
    interface: str | None = None,
    timeout: float = 5.0,
) -> socket.socket:
    """Open a TCP socket (IPv4 or IPv6), strictly bound to `interface` when given.

    Never falls back to an unbound socket if `interface` validation or
    `SO_BINDTODEVICE` fails.
    """
    if interface is not None:
        ok, reason = validate_interface(interface)
        if not ok:
            raise OSError(errno.ENODEV, reason)

    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise socket.gaierror(socket.EAI_NONAME, f"no address found for {host}")

    last_err: OSError | None = None
    for family, socktype, proto, _canon, sockaddr in infos:
        sock = socket.socket(family, socktype, proto)
        try:
            sock.settimeout(timeout)
            if interface is not None:
                # Strict bind: do NOT suppress ENODEV/EPERM or fall back unbound.
                try:
                    sock.setsockopt(
                        socket.SOL_SOCKET,
                        _SO_BINDTODEVICE,
                        interface.encode("ascii") + b"\0",
                    )
                except OSError as bind_exc:
                    sock.close()
                    raise OSError(
                        bind_exc.errno or errno.EPERM,
                        f"cannot bind probe socket to '{interface}': {bind_exc.strerror or bind_exc}",
                    ) from bind_exc
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            sock.close()
            last_err = exc
            # Never retry another address family if binding itself failed.
            if interface is not None and f"cannot bind probe socket to '{interface}'" in str(exc):
                raise
    assert last_err is not None  # noqa: S101
    raise last_err


class _BoundHTTPConnection(http.client.HTTPConnection):
    """HTTPConnection whose socket is strictly bound to an interface."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        timeout: float = 10.0,
        *,
        interface: str | None = None,
    ) -> None:
        super().__init__(host, port=port, timeout=timeout)
        self._interface = interface
        self.connect_latency_ms: float | None = None

    def connect(self) -> None:
        t0 = time.perf_counter()
        self.sock = connect_bound_socket(
            self.host,
            self.port,
            interface=self._interface,
            timeout=self.timeout or 10.0,
        )
        self.connect_latency_ms = (time.perf_counter() - t0) * 1000.0


class _BoundHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection whose underlying TCP socket is strictly bound before TLS."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        timeout: float = 10.0,
        *,
        interface: str | None = None,
    ) -> None:
        super().__init__(host, port=port, timeout=timeout)
        self._interface = interface
        self.connect_latency_ms: float | None = None

    def connect(self) -> None:
        t0 = time.perf_counter()
        raw = connect_bound_socket(
            self.host,
            self.port,
            interface=self._interface,
            timeout=self.timeout or 10.0,
        )
        self.connect_latency_ms = (time.perf_counter() - t0) * 1000.0
        ctx = self._context if self._context is not None else ssl.create_default_context()
        try:
            self.sock = ctx.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def _open_bound_connection(
    url: str,
    *,
    interface: str | None,
    timeout: float,
) -> tuple[_BoundHTTPConnection | _BoundHTTPSConnection, str, str]:
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        raise ValueError(f"Missing host in probe URL: {url!r}")
    scheme = parsed.scheme.lower()
    port = parsed.port or (443 if scheme == "https" else 80)
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    if scheme == "https":
        conn: _BoundHTTPConnection | _BoundHTTPSConnection = _BoundHTTPSConnection(
            host, port, timeout=timeout, interface=interface
        )
    else:
        conn = _BoundHTTPConnection(host, port, timeout=timeout, interface=interface)
    host_header = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return conn, target, host_header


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
    """Detect captive portals via generate_204-style endpoints without following redirects.

    When `interface` is given, strictly binds the socket with `SO_BINDTODEVICE`
    and fails closed with `NO_ROUTE` if the interface is unavailable or unbindable.
    """
    try:
        _validate_http_url(url)
    except ValueError:
        return ReachabilityState.UNKNOWN

    if interface is not None:
        ok, reason = validate_interface(interface)
        if not ok:
            logger.debug("Captive probe rejected: %s", reason)
            return ReachabilityState.NO_ROUTE

    conn: _BoundHTTPConnection | _BoundHTTPSConnection | None = None
    try:
        conn, target, host_header = _open_bound_connection(url, interface=interface, timeout=timeout)
        conn.request(
            "GET",
            target,
            headers={
                "Host": host_header,
                "User-Agent": f"SmartLink/{__version__}",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        code = resp.status
        if code == 204:
            return ReachabilityState.OK
        if code in {200, *_REDIRECT_CODES}:
            return ReachabilityState.CAPTIVE_PORTAL
        return ReachabilityState.UNKNOWN
    except TimeoutError:
        return ReachabilityState.TIMEOUT
    except socket.gaierror:
        return ReachabilityState.DNS_FAILURE
    except OSError as exc:
        msg = str(exc).lower()
        if "name or service" in msg or "nodename" in msg:
            return ReachabilityState.DNS_FAILURE
        return ReachabilityState.NO_ROUTE
    finally:
        if conn is not None:
            conn.close()


def _preflight_latency(url: str, interface: str | None, timeout: float) -> float | None:
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "speed.cloudflare.com"
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        t0 = time.perf_counter()
        sock = connect_bound_socket(host, port, interface=interface, timeout=timeout)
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
    """Download at most `max_bytes` on `interface`. Capacity uses payload-only timing.

    Strictly binds the HTTP/HTTPS download socket to `interface` via `SO_BINDTODEVICE`
    when `interface` is provided. Refuses unbound fallback if the interface is missing,
    down, disconnected, or cannot be bound.
    """
    try:
        _validate_http_url(url)
    except ValueError as exc:
        return SampleResult(None, None, 0, ReachabilityState.UNKNOWN, str(exc))

    if interface is not None:
        ok, reason = validate_interface(interface)
        if not ok:
            return SampleResult(None, None, 0, ReachabilityState.NO_ROUTE, reason)

    max_bytes = max(16_384, int(max_bytes))
    conn: _BoundHTTPConnection | _BoundHTTPSConnection | None = None
    start = time.perf_counter()
    first_byte: float | None = None
    consumed = 0
    try:
        conn, target, host_header = _open_bound_connection(url, interface=interface, timeout=timeout)
        conn.request(
            "GET",
            target,
            headers={
                "Host": host_header,
                "User-Agent": f"SmartLink/{__version__}",
                "Range": f"bytes=0-{max_bytes - 1}",
                "Connection": "close",
            },
        )
        latency_ms = conn.connect_latency_ms
        resp = conn.getresponse()
        if resp.status in _REDIRECT_CODES:
            return SampleResult(
                None,
                latency_ms,
                0,
                ReachabilityState.CAPTIVE_PORTAL,
                f"redirect ({resp.status}) received during capacity probe; not followed",
            )
        if resp.status not in {200, 206}:
            return SampleResult(
                None,
                latency_ms,
                0,
                ReachabilityState.UNKNOWN,
                f"unexpected HTTP status {resp.status} during capacity probe",
            )
        while consumed < max_bytes:
            chunk = resp.read(min(32_768, max_bytes - consumed))
            if not chunk:
                break
            if first_byte is None:
                first_byte = time.perf_counter()
            consumed += len(chunk)
        end = time.perf_counter()
        if consumed == 0:
            return SampleResult(
                None,
                latency_ms,
                0,
                ReachabilityState.TIMEOUT,
                "empty HTTP capacity response",
            )
        wall = max(end - start, 1e-6)
        wall_mbps = (consumed * 8) / wall / 1_000_000
        setup_ms = ((first_byte - start) * 1000.0) if first_byte else None
        if first_byte is not None:
            payload_dt = max(end - first_byte, 1e-4)
            payload_mbps = (consumed * 8) / payload_dt / 1_000_000
        else:
            payload_mbps = wall_mbps
        mbps = payload_mbps if payload_mbps and payload_mbps > 0 else wall_mbps
        bound_note = f"bound={interface}" if interface is not None else "unbound"
        return SampleResult(
            download_mbps=round(mbps, 3),
            latency_ms=latency_ms,
            bytes_consumed=consumed,
            reachability=ReachabilityState.OK,
            notes=(
                f"payload-timed HTTP sample ({bound_note}) capped at {max_bytes} bytes; "
                f"wall={wall_mbps:.2f} Mbps setup={setup_ms:.0f}ms"
                if setup_ms is not None
                else f"http sample ({bound_note}) capped at {max_bytes} bytes"
            ),
            wall_mbps=round(wall_mbps, 3),
            payload_mbps=round(payload_mbps, 3) if payload_mbps is not None else None,
            setup_ms=round(setup_ms, 1) if setup_ms is not None else None,
        )
    except TimeoutError:
        return SampleResult(None, None, consumed, ReachabilityState.TIMEOUT, "timeout")
    except socket.gaierror as exc:
        return SampleResult(None, None, consumed, ReachabilityState.DNS_FAILURE, str(exc))
    except OSError as exc:
        msg = str(exc).lower()
        if "name or service" in msg or "nodename" in msg:
            state = ReachabilityState.DNS_FAILURE
        else:
            state = ReachabilityState.NO_ROUTE
        return SampleResult(None, None, consumed, state, str(exc))
    finally:
        if conn is not None:
            conn.close()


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
    url: str = DEFAULT_CAPACITY_URL,
    interface: str | None = None,
    limited: bool = False,
    min_mbps: float = 7.0,
    recovery_mbps: float = 10.0,
    timeout: float = 12.0,
) -> SampleResult:
    """
    First sample at `max_bytes`. If the result is near 7/10 Mbps thresholds and
    the link is not limited, take one confirmation sample capped at confirm_bytes.
    """
    first = sample_http_download(
        max_bytes=max_bytes, url=url, interface=interface, timeout=timeout
    )
    if limited or not needs_confirmation_sample(
        first.download_mbps, min_mbps=min_mbps, recovery_mbps=recovery_mbps
    ):
        first.notes += "; adaptive: single sample"
        return first
    second = sample_http_download(
        max_bytes=confirm_bytes, url=url, interface=interface, timeout=timeout
    )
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
