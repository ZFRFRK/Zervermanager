#!/usr/bin/env bash
# Install or remove Zervermanager on Debian and Ubuntu Server.
#   sudo ./install.sh              install or update
#   sudo ./install.sh --uninstall  remove the program, keep your data
set -euo pipefail

PREFIX="${PREFIX:-}"                      # set only for packaging and tests
APP_DIR="$PREFIX/opt/zervermanager/app"
BIN="$PREFIX/usr/local/bin/zervermanager"
COMPLETION="$PREFIX/etc/bash_completion.d/zervermanager"
SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

fail() { echo "Error: $*" >&2; exit 1; }

[[ -n "$PREFIX" || $EUID -eq 0 ]] || fail "run with sudo"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -rf -- "$APP_DIR"
    rm -f -- "$BIN" "$COMPLETION"
    echo "Removed. Settings, backups and app data were kept."
    exit 0
fi
[[ $# -eq 0 ]] || fail "unknown option: $1"

# shellcheck disable=SC1091
. /etc/os-release
[[ "$ID" == "debian" || "$ID" == "ubuntu" ]] || fail "$PRETTY_NAME is not supported yet"
command -v python3 >/dev/null || { apt-get update && apt-get install -y python3; }

for item in zervermanager.py zm web_config; do
    [[ -e "$SOURCE/$item" ]] || fail "$item is missing next to install.sh"
done

mkdir -p "$APP_DIR" "$(dirname "$BIN")" "$(dirname "$COMPLETION")"
rm -rf -- "$APP_DIR/zm" "$APP_DIR/web_config"
cp -r "$SOURCE/zervermanager.py" "$SOURCE/zm" "$SOURCE/web_config" "$APP_DIR/"
find "$APP_DIR" -name __pycache__ -type d -exec rm -rf {} +
printf '#!/bin/sh\nexec python3 /opt/zervermanager/app/zervermanager.py "$@"\n' > "$BIN"
chmod 755 "$BIN"
cp "$SOURCE/completions/zervermanager.bash" "$COMPLETION"
echo "Installed. Start it with: sudo zervermanager"
