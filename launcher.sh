#!/usr/bin/env bash
# Puts Plevel and its icon in the application menu. install.sh runs this, and so does run.sh when
# an update brought a new icon.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons"

for size in 16 24 32 48 64 128 256 512; do
    mkdir -p "$ICONS/hicolor/${size}x${size}/apps"
    cp "$DIR/assets/icons/plevel-$size.png" "$ICONS/hicolor/${size}x${size}/apps/plevel.png"
done
rm -f "$ICONS/plevel.svg"       # the icon of older versions
gtk-update-icon-cache -q -t "$ICONS/hicolor" 2>/dev/null || true

mkdir -p "$APPS"
cat > "$APPS/plevel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Plevel
Comment=Work with your local AI models
Exec="$DIR/run.sh"
Icon=plevel
Terminal=false
Categories=Development;Utility;
StartupWMClass=plevel
EOF
update-desktop-database "$APPS" 2>/dev/null || true
