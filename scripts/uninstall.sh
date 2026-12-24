#!/usr/bin/env bash
set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
VENV="${SMARTLINK_VENV:-$PREFIX/share/smartlink/venv}"

systemctl --user disable --now smartlink.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/smartlink.service"
rm -f "$PREFIX/bin/smartlink"
rm -f "$PREFIX/share/applications/smartlink.desktop"
rm -rf "$VENV"

echo "SmartLink binaries removed."
echo "Config/data left in place:"
echo "  ~/.config/smartlink"
echo "  ~/.local/share/smartlink"
echo "Remove those directories manually if desired."
