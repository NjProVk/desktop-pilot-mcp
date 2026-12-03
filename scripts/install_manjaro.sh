#!/usr/bin/env bash
# Install desktop-pilot on Manjaro / Arch Linux.
#   bash scripts/install_manjaro.sh            # X11 essentials
#   bash scripts/install_manjaro.sh --wayland  # + experimental Wayland tools
set -euo pipefail
cd "$(dirname "$0")/.."

PKGS=(python uv tk xclip xsel at-spi2-core python-gobject tesseract tesseract-data-rus tesseract-data-eng)
if [[ "${1:-}" == "--wayland" ]]; then
  PKGS+=(grim ydotool wtype wl-clipboard)
fi
sudo pacman -S --needed "${PKGS[@]}"

# A venv on the SYSTEM python with system site-packages, so that 'gi' (python-gobject) is
# importable for AT-SPI accessibility.
uv venv --python /usr/bin/python --system-site-packages --allow-existing .venv
uv sync

if [[ "${1:-}" == "--wayland" ]]; then
  systemctl --user enable --now ydotool.service || echo "start ydotoold manually (needs access to /dev/uinput)"
  echo "KDE: install kdotool from the AUR for window management (e.g. 'yay -S kdotool')."
fi

echo
echo "Session type: ${XDG_SESSION_TYPE:-unknown}"
uv run desktop-pilot diagnose || true
echo
echo "Server command for your MCP client: $(pwd)/.venv/bin/desktop-pilot"
