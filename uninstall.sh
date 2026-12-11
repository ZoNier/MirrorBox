#!/usr/bin/env bash
# MirrorBox — безпечне видалення.
# Використання:  sudo bash uninstall.sh [--yes]
#   --yes           не питати підтвердження (для автоматизації)
# Видаляє програму, конфігурацію, резервні копії та системний акаунт.
# Кореневий каталог з користувацькими файлами ніколи не видаляється.
set -Eeuo pipefail

APP_NAME="mirrorbox"
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
BACKUP_ROOT="${MIRRORBOX_BACKUP_DIR:-/var/backups/mirrorbox}"
SERVICE_USER="mirrorbox"

ASSUME_YES=0
for arg in "$@"; do
  case "$arg" in
    --yes) ASSUME_YES=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Невідомий параметр: $arg" >&2; exit 1 ;;
  esac
done

info() { echo "==> $*"; }
warn() { echo "УВАГА: $*" >&2; }
die()  { echo "ПОМИЛКА: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "потрібні права root. Запустіть: sudo bash uninstall.sh"

# Захист від небезпечних шляхів, якщо змінні середовища задані неправильно
for p in "$INSTALL_DIR" "$CONFIG_DIR" "$BACKUP_ROOT"; do
  case "$p" in ""|"/"|"/etc"|"/opt"|"/usr"|"/var"|"/home"|"/mnt"|"/root"|"/var/backups"|"/etc/systemd"|"/etc/systemd/system"|*"/../"*|*/..|*"/./"*|*/.)
    die "небезпечний шлях для видалення: '$p'" ;;
  esac
done
case "$UNIT_FILE" in
  /etc/systemd/system/*.service) ;;
  *) die "unit має бути окремим .service-файлом у /etc/systemd/system" ;;
esac
case "$UNIT_FILE" in *"/../"*|*/..|*"/./"*|*/.) die "небезпечний шлях unit: '$UNIT_FILE'" ;; esac

# Validate the account before any destructive operation.
if id -u "$SERVICE_USER" >/dev/null 2>&1; then
  service_uid="$(id -u "$SERVICE_USER")"
  [ "$service_uid" -gt 0 ] && [ "$service_uid" -lt 1000 ] \
    || die "$SERVICE_USER не схожий на системного користувача; відмовляюся видаляти його або продовжувати очищення"
fi

root_dir="/mnt/mirrorbox"
if [ -f "$CONFIG_DIR/settings.json" ]; then
  root_dir="$(python3 - "$CONFIG_DIR/settings.json" <<'PY' 2>/dev/null || echo /mnt/mirrorbox
import json, sys
print(json.load(open(sys.argv[1])).get("filesystem", {}).get("root_directory", "/mnt/mirrorbox"))
PY
)"
fi

echo "Буде видалено:"
echo "  - службу $APP_NAME та unit $UNIT_FILE"
echo "  - програмні файли та virtualenv: $INSTALL_DIR"
echo "  - конфігурацію: $CONFIG_DIR"
echo "  - резервні копії: $BACKUP_ROOT"
echo "  - журнали та службові runtime-файли MirrorBox"
echo "  - системного користувача та групу: $SERVICE_USER"
echo "Буде збережено:"
echo "  - ваші файли в $root_dir (скрипт їх ніколи не видаляє)"
echo

if [ "$ASSUME_YES" -ne 1 ]; then
  read -r -p "Продовжити? Введіть 'yes': " answer
  [ "$answer" = "yes" ] || { echo "Скасовано."; exit 0; }
fi

if command -v systemctl >/dev/null 2>&1; then
  info "Зупинка та вимкнення служби"
  systemctl stop "$APP_NAME" 2>/dev/null || true
  systemctl disable "$APP_NAME" 2>/dev/null || true
fi
if [ -f "$UNIT_FILE" ]; then
  rm -f "$UNIT_FILE"
  command -v systemctl >/dev/null 2>&1 && { systemctl daemon-reload; systemctl reset-failed "$APP_NAME" 2>/dev/null || true; }
fi

if [ -d "$INSTALL_DIR" ]; then
  info "Видалення $INSTALL_DIR"
  rm -rf -- "$INSTALL_DIR"
fi

info "Видалення конфігурації та резервних копій"
rm -rf -- "$CONFIG_DIR" "$BACKUP_ROOT"

# Journald is shared system infrastructure; remove only MirrorBox-specific
# classic log/runtime files, never purge the global journal.
rm -f /var/log/mirrorbox /var/log/mirrorbox.log
rm -rf /var/log/mirrorbox
rm -f /run/mirrorbox* /var/cache/mirrorbox
rm -rf /var/cache/mirrorbox

if id -u "$SERVICE_USER" >/dev/null 2>&1; then
  info "Видалення системного користувача $SERVICE_USER"
  userdel "$SERVICE_USER" 2>/dev/null || die "не вдалося видалити користувача $SERVICE_USER"
fi
if getent group "$SERVICE_USER" >/dev/null 2>&1; then
  group_entry="$(getent group "$SERVICE_USER")"
  group_gid="$(printf '%s' "$group_entry" | cut -d: -f3)"
  group_members="$(printf '%s' "$group_entry" | cut -d: -f4)"
  other_primary_users="$(awk -F: -v gid="$group_gid" -v user="$SERVICE_USER" '$4==gid && $1!=user {print $1}' /etc/passwd)"
  if [ -z "$group_members" ] && [ -z "$other_primary_users" ]; then
    info "Видалення системної групи $SERVICE_USER"
    groupdel "$SERVICE_USER" 2>/dev/null || warn "не вдалося видалити групу $SERVICE_USER"
  else
    warn "Групу $SERVICE_USER залишено: вона має інших учасників/власників"
  fi
fi

info "MirrorBox видалено. Ваші дані в $root_dir не зачеплено."
