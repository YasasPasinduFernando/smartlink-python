"""Linux-specific helpers. Never changes firewall or unrelated settings."""

from __future__ import annotations


def standby_metric_route_hint(interface: str) -> str:
    """
    Guidance for preventing unintended traffic on a standby limited interface.

    SmartLink does not silently rewrite routing policy. Operators may raise the
    interface metric so the default route prefers the unlimited interface.
    """
    return (
        f"To deprioritize standby interface {interface}, raise its IPv4 route metric "
        f"via NetworkManager (e.g. ipv4.route-metric) so the unlimited interface wins. "
        "SmartLink will not bypass VPN routing or alter firewall rules."
    )


def systemd_user_unit_text(exec_start: str = "smartlink") -> str:
    return f"""[Unit]
Description=SmartLink Intelligent Network Manager
After=NetworkManager.service graphical-session.target
Wants=NetworkManager.service

[Service]
Type=simple
ExecStart={exec_start}
Restart=on-failure
RestartSec=5
Environment=SMARTLINK_DRY_RUN=1

[Install]
WantedBy=default.target
"""
