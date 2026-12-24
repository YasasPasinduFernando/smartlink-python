"""Safe nmcli wrappers — never store Wi-Fi passwords; use existing NM profiles."""

from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass

logger = logging.getLogger(__name__)

NMCLI = shutil.which("nmcli") or "nmcli"


@dataclass(slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run_nmcli(
    args: list[str],
    *,
    timeout: float = 20.0,
    check: bool = False,
) -> CommandResult:
    """Execute nmcli with a timeout. Does not elevate privileges."""
    cmd = [NMCLI, *args]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        result = CommandResult(proc.returncode, proc.stdout or "", proc.stderr or "")
        if check and not result.ok:
            raise RuntimeError(f"nmcli failed ({result.returncode}): {result.stderr.strip()}")
        return result
    except FileNotFoundError:
        logger.error("nmcli not found on PATH")
        return CommandResult(127, "", "nmcli not found")
    except subprocess.TimeoutExpired:
        logger.warning("nmcli timed out: %s", " ".join(cmd))
        return CommandResult(124, "", "timeout")


def parse_terse_table(stdout: str, fields: list[str]) -> list[dict[str, str]]:
    """Parse `nmcli -t -f ...` colon-separated output with escaped colons."""
    rows: list[dict[str, str]] = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        values = _split_nmcli_line(line)
        if len(values) < len(fields):
            values.extend([""] * (len(fields) - len(values)))
        rows.append(dict(zip(fields, values, strict=False)))
    return rows


def _split_nmcli_line(line: str) -> list[str]:
    """Split nmcli terse output respecting backslash-escaped colons."""
    parts: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == ":":
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf))
    return parts
