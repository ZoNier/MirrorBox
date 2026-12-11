#!/usr/bin/env bash
# MirrorBox installer — Debian 12/13 and Armbian
set -Eeuo pipefail
APP=mirrorbox
SERVICE_USER=mirrorbox
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
CONFIG_FILE="$CONFIG_DIR/settings.json"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
REPO="${MIRRORBOX_REPO:-ZoNier/MirrorBox}"
REF="${MIRRORBOX_REF:-main}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP=""
info(){ printf '==> %s\n' "$*"; }
die(){ printf 'ERROR: %s\n' "$*" >&2; exit 1; }
STEP=0
checklist(){ printf "\nMirrorBox install checklist: %s\n" "$1"; printf "  [✓] completed stages\n"; printf "  [>] current stage / [ ] remaining stages\n"; }
next_step(){ STEP=$((STEP+1)); printf "\n[%d/9] %s\n" "$STEP" "$1"; }
cleanup(){ [ -z "$TMP" ] || rm -rf -- "$TMP"; }
trap cleanup EXIT
[ "$(id -u)" -eq 0 ] || die "Run as root: sudo bash install.sh"
[ "$INSTALL_DIR" = "/opt/mirrorbox" ] || die "Unsupported INSTALL_DIR; expected /opt/mirrorbox"
[ "$CONFIG_DIR" = "/etc/mirrorbox" ] || die "Unsupported CONFIG_DIR; expected /etc/mirrorbox"
[ "$UNIT_FILE" = "/etc/systemd/system/mirrorbox.service" ] || die "Unsupported UNIT_FILE; expected /etc/systemd/system/mirrorbox.service"
next_step "OS and privileges"
[ -r /etc/os-release ] || die "Cannot identify operating system"
. /etc/os-release
if ! { [ -f /etc/armbian-release ] || [ "${ID:-}" = armbian ] || { [ "${ID:-}" = debian ] && [[ "${VERSION_ID:-}" =~ ^(12|13)$ ]]; }; }; then
  [ "${MIRRORBOX_FORCE:-0}" = 1 ] || die "Supported: Debian 12/13 and Armbian"
fi
command -v systemctl >/dev/null || die "systemd is required"
checklist "OS verified"
next_step "System dependencies"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip ca-certificates curl tar
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' || die "Python 3.11+ required"
checklist "Dependencies installed"
next_step "Get application source"
if [ -f "$SCRIPT_DIR/app/run.py" ] && [ -f "$SCRIPT_DIR/requirements.txt" ]; then
 SRC="$SCRIPT_DIR"
else
 TMP="$(mktemp -d)"
 curl -fsSL --retry 3 "https://github.com/$REPO/archive/$REF.tar.gz" -o "$TMP/src.tar.gz"
 tar -xzf "$TMP/src.tar.gz" -C "$TMP"
 SRC="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -n1)"
 [ -f "$SRC/app/run.py" ] || die "Unexpected source archive layout"
fi
checklist "Source ready"
next_step "Create service account"
getent group "$SERVICE_USER" >/dev/null || groupadd --system "$SERVICE_USER"
id -u "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --gid "$SERVICE_USER" --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$SERVICE_USER"
# Build/refresh only runtime payload; never install repository documentation or installer.
checklist "Service account ready"
next_step "Deploy runtime files"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$INSTALL_DIR" "$INSTALL_DIR/scripts"
rm -rf "$INSTALL_DIR/app.new"
cp -a "$SRC/app" "$INSTALL_DIR/app.new"
find "$INSTALL_DIR/app.new" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$INSTALL_DIR/app.old"
[ ! -d "$INSTALL_DIR/app" ] || mv "$INSTALL_DIR/app" "$INSTALL_DIR/app.old"
mv "$INSTALL_DIR/app.new" "$INSTALL_DIR/app"
rm -rf "$INSTALL_DIR/app.old"
install -m 0644 "$SRC/requirements.txt" "$INSTALL_DIR/requirements.txt"
install -m 0644 "$SRC/VERSION" "$INSTALL_DIR/VERSION"
install -m 0644 "$SRC/scripts/mirrorbox.service" "$INSTALL_DIR/scripts/mirrorbox.service"
install -m 0550 "$SRC/update.sh" "$INSTALL_DIR/update.sh"
install -m 0550 "$SRC/uninstall.sh" "$INSTALL_DIR/uninstall.sh"
rm -f "$INSTALL_DIR/README.md" "$INSTALL_DIR/install.sh" "$INSTALL_DIR/settings.example.json"
checklist "Runtime deployed"
next_step "Prepare Python virtual environment"
[ -x "$INSTALL_DIR/venv/bin/python" ] || python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/python" -m pip install --disable-pip-version-check --quiet --upgrade pip
"$INSTALL_DIR/venv/bin/python" -m pip install --disable-pip-version-check --quiet --no-cache-dir -r "$INSTALL_DIR/requirements.txt"
checklist "Python dependencies installed"
next_step "Configure settings and data root"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$CONFIG_DIR"
if [ ! -f "$CONFIG_FILE" ]; then install -m 0640 "$SRC/settings.example.json" "$CONFIG_FILE"; fi
chown "$SERVICE_USER:$SERVICE_USER" "$CONFIG_DIR" "$CONFIG_FILE"
chmod 0750 "$CONFIG_DIR"; chmod 0640 "$CONFIG_FILE"
ROOT_DIR="$(python3 - "$CONFIG_FILE" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get("filesystem",{}).get("root_directory","/mnt/mirrorbox"))
PY
)"
case "$ROOT_DIR" in /*) ;; *) die "filesystem.root_directory must be absolute" ;; esac
if [ ! -d "$ROOT_DIR" ]; then install -d -o root -g "$SERVICE_USER" -m 0750 "$ROOT_DIR"; fi
# Runtime tree owned by service account; code is read/execute-only for the daemon.
checklist "Configuration ready"
next_step "Set permissions and configure systemd"
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
find "$INSTALL_DIR" -type f -exec chmod 0640 {} +
# Restore executable permissions only for regular files inside venv/bin.
# Never chmod through symlinks: they may resolve to system Python binaries.
find "$INSTALL_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0550 {} +
PYTHON_BIN="$(readlink -f "$INSTALL_DIR/venv/bin/python")"
case "$PYTHON_BIN" in
  "$INSTALL_DIR"/venv/*)
    [ -x "$PYTHON_BIN" ] || chmod 0550 "$PYTHON_BIN"
    ;;
  *)
    [ -x "$PYTHON_BIN" ] || die "External Python interpreter is not executable: $PYTHON_BIN. Repair its system package permissions first."
    ;;
esac
chmod 0550 "$INSTALL_DIR/update.sh" "$INSTALL_DIR/uninstall.sh"
[ -x "$INSTALL_DIR/venv/bin/python" ] || die "venv interpreter is not executable after permission setup"
install -m 0644 "$INSTALL_DIR/scripts/mirrorbox.service" "$UNIT_FILE"
systemctl daemon-reload
systemctl enable mirrorbox >/dev/null
systemctl restart mirrorbox
checklist "systemd configured"
next_step "Health check"
HOST="$(python3 - "$CONFIG_FILE" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get("app",{}).get("host","127.0.0.1"))
PY
)"
PORT="$(python3 - "$CONFIG_FILE" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get("app",{}).get("port",8765))
PY
)"
for _ in $(seq 1 25); do
 if systemctl is-active --quiet mirrorbox && curl -fsS --max-time 2 "http://127.0.0.1:$PORT/healthz" >/dev/null; then
  checklist "All 9 stages completed successfully"
info "MirrorBox installed and healthy: http://$HOST:$PORT"
  info "Runtime: $INSTALL_DIR; config: $CONFIG_FILE; logs: journalctl -u mirrorbox"
  exit 0
 fi
 sleep 1
done
checklist "Installation stopped: health check failed"
systemctl --no-pager status mirrorbox >&2 || true
journalctl -u mirrorbox -n 40 --no-pager >&2 || true
die "Service health check failed"
