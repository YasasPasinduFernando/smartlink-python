#!/usr/bin/env bash
# Reproducible user-local installation for SmartLink (Python reference)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
VENV="${SMARTLINK_VENV:-$PREFIX/share/smartlink/venv}"
ENABLE_USER_SERVICE="${ENABLE_USER_SERVICE:-0}"
DEFAULT_MODE="${DEFAULT_MODE:-dry-run}"  # dry-run | simulate | live

python3 -m venv "$VENV"
# shellcheck disable=SC1091
source "$VENV/bin/activate"
pip install -U pip
pip install -e "$ROOT"

mkdir -p "$PREFIX/bin" "$PREFIX/share/applications" \
  "$HOME/.config/systemd/user" "$HOME/.config/smartlink"

ln -sf "$VENV/bin/smartlink" "$PREFIX/bin/smartlink"

case "$DEFAULT_MODE" in
  simulate) EXEC_ARGS="--simulate" ;;
  live) EXEC_ARGS="--live" ;;
  *) EXEC_ARGS="--dry-run" ;;
esac

cat > "$PREFIX/share/applications/smartlink.desktop" <<EOF
[Desktop Entry]
Name=SmartLink
Comment=Intelligent Network Manager for Linux
Exec=$PREFIX/bin/smartlink $EXEC_ARGS
Icon=network-wireless
Terminal=false
Type=Application
Categories=Network;System;
StartupNotify=true
EOF

# systemd user unit — defaults to dry-run / headless unless overridden
cat > "$HOME/.config/systemd/user/smartlink.service" <<EOF
[Unit]
Description=SmartLink Intelligent Network Manager
After=NetworkManager.service graphical-session.target
Wants=NetworkManager.service

[Service]
Type=simple
ExecStart=$PREFIX/bin/smartlink --headless $EXEC_ARGS
Restart=on-failure
RestartSec=5
Environment=SMARTLINK_DRY_RUN=1

[Install]
WantedBy=default.target
EOF

if [[ "$ENABLE_USER_SERVICE" == "1" ]]; then
  systemctl --user daemon-reload
  systemctl --user enable --now smartlink.service
  echo "Enabled systemd --user smartlink.service"
fi

cat <<EOF
Installed SmartLink (Python reference)
  binary : $PREFIX/bin/smartlink
  desktop: $PREFIX/share/applications/smartlink.desktop
  mode   : $DEFAULT_MODE ($EXEC_ARGS)

Try:
  smartlink --simulate
  smartlink --headless --once --simulate

Optional autostart:
  ENABLE_USER_SERVICE=1 $0

Uninstall:
  $ROOT/scripts/uninstall.sh
EOF
