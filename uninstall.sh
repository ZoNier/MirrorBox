#!/usr/bin/env bash
# MirrorBox — безпечне видалення.
# Використання:  sudo bash uninstall.sh [--yes] [--purge-config] [--remove-user]
#   --yes           не питати підтвердження (для автоматизації)
#   --purge-config  видалити також /etc/mirrorbox і резервні копії оновлень
#   --remove-user   видалити системного користувача mirrorbox
# Кореневий каталог з файлами (за замовчуванням /mnt/mirrorbox) НІКОЛИ не видаляється.
set -Eeuo pipefail

APP_NAME="mirrorbox"
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
BACKUP_ROOT="${MIRRORBOX_BACKUP_DIR:-/var/backups/mirrorbox}"
SERVICE_USER="mirrorbox"

ASSUME_YES=0; PURGE_CONFIG=0; REMOVE_USER=0
for arg in "$@"; do
  case "$arg" in
    --yes) ASSUME_YES=1 ;;
    --purge-config) PURGE_CONFIG=1 ;;
    --remove-user) REMOVE_USER=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Невідомий параметр: $arg" >&2; exit 1 ;;
  esac
done

info() { echo "==> $*"; }
die()  { echo "ПОМИЛКА: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "потрібні права root. Запустіть: sudo bash uninstall.sh"

# Захист від небезпечних шляхів, якщо змінні середовища задані неправильно
for p in "$INSTALL_DIR" "$CONFIG_DIR"; do
  case "$p" in ""|"/"|"/etc"|"/opt"|"/usr"|"/var"|"/home"|"/mnt"|"/root") die "небезпечний шлях для видалення: '$p'" ;; esac
done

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
[ "$PURGE_CONFIG" -eq 1 ] && echo "  - конфігурацію $CONFIG_DIR та резервні копії $BACKUP_ROOT"
[ "$REMOVE_USER" -eq 1 ] && echo "  - користувача $SERVICE_USER"
echo "Буде збережено:"
[ "$PURGE_CONFIG" -eq 0 ] && echo "  - конфігурацію $CONFIG_DIR"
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

if [ "$PURGE_CONFIG" -eq 1 ]; then
  if [ "$ASSUME_YES" -ne 1 ]; then
    read -r -p "Остаточно видалити конфігурацію $CONFIG_DIR? Введіть 'yes': " answer
    [ "$answer" = "yes" ] || { echo "Конфігурацію збережено."; PURGE_CONFIG=0; }
  fi
  if [ "$PURGE_CONFIG" -eq 1 ]; then
    info "Видалення конфігурації та резервних копій"
    rm -rf -- "$CONFIG_DIR" "$BACKUP_ROOT"
  fi
fi

if [ "$REMOVE_USER" -eq 1 ] && id -u "$SERVICE_USER" >/dev/null 2>&1; then
  info "Видалення користувача $SERVICE_USER"
  userdel "$SERVICE_USER" 2>/dev/null || echo "Не вдалося видалити користувача $SERVICE_USER" >&2
fi

info "MirrorBox видалено. Ваші дані в $root_dir не зачеплено."
