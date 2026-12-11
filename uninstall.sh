#!/usr/bin/env bash
# Completely remove MirrorBox software, config, service account and app-managed state.
# User content configured as filesystem.root_directory is deliberately preserved.
set -Eeuo pipefail
APP=mirrorbox
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
BACKUP_ROOT="${MIRRORBOX_BACKUP_DIR:-/var/backups/mirrorbox}"
SERVICE_USER=mirrorbox
ASSUME_YES=0
for arg in "$@"; do
 case "$arg" in --yes) ASSUME_YES=1 ;; -h|--help) echo "Usage: sudo bash uninstall.sh [--yes]"; exit 0 ;; *) echo "Unknown option: $arg" >&2; exit 1 ;; esac
done
[ "$(id -u)" -eq 0 ] || { echo "Run as root" >&2; exit 1; }
[ "$INSTALL_DIR" = "/opt/mirrorbox" ] || { echo "Unsupported INSTALL_DIR" >&2; exit 1; }
[ "$CONFIG_DIR" = "/etc/mirrorbox" ] || { echo "Unsupported CONFIG_DIR" >&2; exit 1; }
[ "$UNIT_FILE" = "/etc/systemd/system/mirrorbox.service" ] || { echo "Unsupported UNIT_FILE" >&2; exit 1; }
[ "$BACKUP_ROOT" = "/var/backups/mirrorbox" ] || { echo "Unsupported BACKUP_ROOT" >&2; exit 1; }
# Strict path guard: prevent accidental broad rm -rf from environment overrides.
for p in "$INSTALL_DIR" "$CONFIG_DIR" "$UNIT_FILE" "$BACKUP_ROOT"; do
 case "$p" in ""|"/"|"/opt"|"/etc"|"/usr"|"/var"|"/home"|"/root"|"/mnt"|"/opt/mirrorbox/.."|"/etc/mirrorbox/..") echo "Unsafe removal path: $p" >&2; exit 1 ;; esac
done
DATA_ROOT="/mnt/mirrorbox"
if [ -f "$CONFIG_DIR/settings.json" ]; then
 DATA_ROOT="$(python3 - "$CONFIG_DIR/settings.json" <<'PY' 2>/dev/null || echo /mnt/mirrorbox
import json,sys
print(json.load(open(sys.argv[1])).get("filesystem",{}).get("root_directory","/mnt/mirrorbox"))
PY
)"
fi
printf 'This will remove MirrorBox application, service, configuration, backups and dedicated account:\n'
printf '  %s\n  %s\n  %s\n  %s\n' "$INSTALL_DIR" "$CONFIG_DIR" "$UNIT_FILE" "$BACKUP_ROOT"
printf 'Preserved user data directory: %s\n' "$DATA_ROOT"
[ "$ASSUME_YES" -eq 1 ] || { read -r -p "Type yes to continue: " answer; [ "$answer" = yes ] || { echo "Cancelled."; exit 0; }; }
systemctl stop "$APP" 2>/dev/null || true
systemctl disable "$APP" 2>/dev/null || true
rm -f -- "$UNIT_FILE"
systemctl daemon-reload 2>/dev/null || true
systemctl reset-failed "$APP" 2>/dev/null || true
rm -rf -- "$INSTALL_DIR" "$CONFIG_DIR" "$BACKUP_ROOT"
# Remove app-specific filesystem locations if present; never vacuum the global journal.
rm -rf -- /var/log/mirrorbox /var/lib/mirrorbox /var/cache/mirrorbox
rm -f -- /run/mirrorbox-update.lock /run/lock/mirrorbox-update.lock
if id "$SERVICE_USER" >/dev/null 2>&1; then
 userdel "$SERVICE_USER" 2>/dev/null || { echo "Could not remove service user (possibly still in use)." >&2; exit 1; }
fi
if getent group "$SERVICE_USER" >/dev/null 2>&1; then
 groupdel "$SERVICE_USER" 2>/dev/null || { echo "Could not remove dedicated group (still in use)." >&2; exit 1; }
fi
echo "MirrorBox software, configuration, backups and dedicated account removed."
echo "User data preserved at: $DATA_ROOT"
echo "Note: journald records are governed by system-wide retention and are not selectively deleted."
