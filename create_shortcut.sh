#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_MENU_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

mkdir -p "$APP_MENU_DIR" "$ICON_DIR"
cp "$APP_DIR/assets/icon.svg" "$ICON_DIR/droiddeck.svg"

cat > "$APP_MENU_DIR/droiddeck.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DroidDeck
Comment=Modern scrcpy Phone Mirror, Audio & Transparent Game Keymapper
Exec=$APP_DIR/run.sh
Icon=droiddeck
Terminal=false
Categories=Utility;Game;AudioVideo;
StartupWMClass=DroidDeck
EOF

chmod +x "$APP_MENU_DIR/droiddeck.desktop"
update-desktop-database "$APP_MENU_DIR" 2>/dev/null || true
echo "Desktop launcher installed at: $APP_MENU_DIR/droiddeck.desktop"
