#!/usr/bin/env bash
# MirrorBox — безпечне оновлення з GitHub з автоматичним відкатом.
# Використання:  sudo bash update.sh [--check] [--force] [--local DIR]
#   --check     лише перевірити, чи є нова версія
#   --force     оновити, навіть якщо версія збігається
#   --local DIR взяти нову версію з локального каталогу (замість GitHub)
set -Eeuo pipefail

APP_NAME="mirrorbox"
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
CONFIG_FILE="$CONFIG_DIR/settings.json"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
BACKUP_ROOT="${MIRRORBOX_BACKUP_DIR:-/var/backups/mirrorbox}"
REPO="${MIRRORBOX_REPO:-ZoNier/MirrorBox}"
REF="${MIRRORBOX_REF:-main}"
KEEP_BACKUPS=3
LOCK_FILE="${MIRRORBOX_LOCK_FILE:-/run/mirrorbox-update.lock}"

CHECK_ONLY=0; FORCE=0; LOCAL_SRC=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --force) FORCE=1 ;;
    --local) shift; LOCAL_SRC="${1:-}"; [ -n "$LOCAL_SRC" ] || { echo "--local потребує каталог" >&2; exit 1; } ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Невідомий параметр: $1" >&2; exit 1 ;;
  esac
  shift
done

c_red=$'\033[31m'; c_grn=$'\033[32m'; c_yel=$'\033[33m'; c_off=$'\033[0m'
[ -t 1 ] || { c_red=""; c_grn=""; c_yel=""; c_off=""; }
info() { echo "${c_grn}==>${c_off} $*"; }
warn() { echo "${c_yel}!!${c_off} $*" >&2; }
die()  { echo "${c_red}ПОМИЛКА:${c_off} $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "потрібні права root. Запустіть: sudo bash update.sh"
[ "$INSTALL_DIR" = "/opt/mirrorbox" ] || die "підтримується лише INSTALL_DIR=/opt/mirrorbox"
[ "$CONFIG_DIR" = "/etc/mirrorbox" ] || die "підтримується лише CONFIG_DIR=/etc/mirrorbox"
[ "$UNIT_FILE" = "/etc/systemd/system/mirrorbox.service" ] || die "підтримується лише стандартний systemd unit"
[ "$BACKUP_ROOT" = "/var/backups/mirrorbox" ] || die "підтримується лише BACKUP_ROOT=/var/backups/mirrorbox"
[ -f "$INSTALL_DIR/app/run.py" ] || die "MirrorBox не встановлено в $INSTALL_DIR. Спочатку запустіть install.sh"
[ -e "$INSTALL_DIR/venv/bin/python" ] || die "відсутній virtualenv $INSTALL_DIR/venv"

# Захист від паралельних оновлень
exec 9>"$LOCK_FILE"
flock -n 9 || die "інше оновлення вже виконується"

TMP_DIR="$(mktemp -d)"
BACKUP_DIR=""
STATE="init"   # init -> swapped -> done ; визначає, чи потрібен відкат

REQUIRED_FILES=(app/__init__.py app/main.py app/run.py app/config.py app/services/filesystem.py
                app/templates/index.html app/templates/error.html app/static/css/style.css
                app/static/js/app.js requirements.txt scripts/mirrorbox.service VERSION)

config_value() {
  python3 - "$CONFIG_FILE" "$1" "$2" "$3" <<'PY'
import json, sys
path, section, key, default = sys.argv[1:5]
try:
    print(json.load(open(path)).get(section, {}).get(key, default))
except Exception:
    print(default)
PY
}

health_check() {
  local host port url
  host="$(config_value app host 127.0.0.1)"; port="$(config_value app port 8765)"
  case "$host" in 0.0.0.0|""|"::") host="127.0.0.1" ;; esac
  case "$host" in *:*) host="[$host]" ;; esac
  url="http://$host:$port/healthz"
  for _ in $(seq 1 25); do
    if systemctl is-active --quiet "$APP_NAME" && curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

show_diagnostics() {
  systemctl --no-pager status "$APP_NAME" 2>&1 | tail -n 15 >&2 || true
  journalctl -u "$APP_NAME" -n 40 --no-pager >&2 || true
}

rollback() {
  [ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR/app" ] || { warn "резервної копії немає — відкат неможливий"; return 1; }
  warn "Відкат до попередньої версії з $BACKUP_DIR"
  rm -rf "$INSTALL_DIR/app.failed"
  [ -d "$INSTALL_DIR/app" ] && mv "$INSTALL_DIR/app" "$INSTALL_DIR/app.failed"
  cp -a "$BACKUP_DIR/app" "$INSTALL_DIR/app"
  for f in requirements.txt VERSION; do
    [ -f "$BACKUP_DIR/$f" ] && cp -a "$BACKUP_DIR/$f" "$INSTALL_DIR/$f"
  done
  [ -f "$BACKUP_DIR/mirrorbox.service" ] && install -m 0644 "$BACKUP_DIR/mirrorbox.service" "$UNIT_FILE"
  if [ -f "$BACKUP_DIR/freeze.txt" ]; then
    "$INSTALL_DIR/venv/bin/python" -m pip install --quiet --no-cache-dir -r "$BACKUP_DIR/freeze.txt" \
      || warn "не вдалося повністю відновити залежності"
  fi
  systemctl daemon-reload
  systemctl restart "$APP_NAME" || true
  rm -rf "$INSTALL_DIR/app.failed"
  if health_check; then
    warn "Попередню версію відновлено і служба працює."
  else
    warn "Після відкату служба не стартувала — потрібне ручне втручання."
    show_diagnostics
  fi
}

on_exit() {
  local code=$?
  rm -rf "$TMP_DIR"
  if [ "$code" -ne 0 ] && [ "$STATE" = "swapped" ]; then
    echo "${c_red}Оновлення не вдалося (код $code).${c_off}" >&2
    rollback || true
  elif [ "$code" -ne 0 ]; then
    echo "${c_red}Оновлення перервано до змін у системі (код $code). Поточна версія не змінена.${c_off}" >&2
  fi
  exit "$code"
}
trap on_exit EXIT

CURRENT_VERSION="$(tr -d '[:space:]' < "$INSTALL_DIR/VERSION" 2>/dev/null || echo unknown)"

# --- 1. Отримання нової версії ---------------------------------------------
if [ -n "$LOCAL_SRC" ]; then
  [ -d "$LOCAL_SRC" ] || die "каталог $LOCAL_SRC не існує"
  NEW_SRC="$(cd "$LOCAL_SRC" && pwd)"
  info "Нова версія береться з локального каталогу $NEW_SRC"
else
  info "Перевірка оновлень: $REPO@$REF"
  curl -fsSL --retry 3 "https://github.com/$REPO/archive/$REF.tar.gz" -o "$TMP_DIR/new.tar.gz" \
    || die "не вдалося завантажити архів з GitHub"
  tar -tzf "$TMP_DIR/new.tar.gz" >/dev/null 2>&1 || die "архів пошкоджено"
  mkdir "$TMP_DIR/new"
  tar -xzf "$TMP_DIR/new.tar.gz" -C "$TMP_DIR/new"
  NEW_SRC="$(find "$TMP_DIR/new" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
fi

# --- 2. Перевірка цілісності -----------------------------------------------
for f in "${REQUIRED_FILES[@]}"; do
  [ -f "$NEW_SRC/$f" ] || die "у новій версії відсутній обов'язковий файл: $f"
done
NEW_VERSION="$(tr -d '[:space:]' < "$NEW_SRC/VERSION")"
[ -n "$NEW_VERSION" ] || die "порожній файл VERSION у новій версії"
python3 -m compileall -q "$NEW_SRC/app" >/dev/null 2>&1 || die "у новій версії є синтаксичні помилки Python"
find "$NEW_SRC/app" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

info "Встановлена версія: $CURRENT_VERSION; доступна: $NEW_VERSION"
if [ "$CHECK_ONLY" -eq 1 ]; then
  [ "$CURRENT_VERSION" = "$NEW_VERSION" ] && echo "Оновлень немає." || echo "Є оновлення: $CURRENT_VERSION -> $NEW_VERSION"
  exit 0
fi
if [ "$CURRENT_VERSION" = "$NEW_VERSION" ] && [ "$FORCE" -ne 1 ]; then
  if runuser -u "$APP_NAME" -- "$INSTALL_DIR/venv/bin/python" -V >/dev/null 2>&1; then
    info "Вже встановлена остання версія."
    exit 0
  fi
  warn "Версія актуальна, але virtualenv недоступний сервісному користувачу; запускаю ремонт."
fi

# If a previous install damaged execute bits or used an inaccessible system
# interpreter symlink, rebuild only the virtualenv with local copied binaries.
if ! runuser -u "$APP_NAME" -- "$INSTALL_DIR/venv/bin/python" -V >/dev/null 2>&1; then
  warn "Python virtualenv недоступний користувачу $APP_NAME; відновлюю venv"
  chown -R "$APP_NAME:$APP_NAME" "$INSTALL_DIR"
  find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
  rm -rf -- "$INSTALL_DIR/venv"
  python3 -m venv --copies "$INSTALL_DIR/venv"
  "$INSTALL_DIR/venv/bin/python" -m pip install --quiet --no-cache-dir -r "$INSTALL_DIR/requirements.txt"
  chown -R "$APP_NAME:$APP_NAME" "$INSTALL_DIR"
  find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
  find "$INSTALL_DIR" -type f -exec chmod 0640 {} +
  find "$INSTALL_DIR/venv" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/venv" -type f -exec chmod 0440 {} +
  find "$INSTALL_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0550 {} +
  find "$INSTALL_DIR/app" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/app" -type f -exec chmod 0440 {} +
  find "$INSTALL_DIR/scripts" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/scripts" -type f -exec chmod 0440 {} +
  [ ! -f "$INSTALL_DIR/update.sh" ] || chmod 0550 "$INSTALL_DIR/update.sh"
  [ ! -f "$INSTALL_DIR/uninstall.sh" ] || chmod 0550 "$INSTALL_DIR/uninstall.sh"
  runuser -u "$APP_NAME" -- "$INSTALL_DIR/venv/bin/python" -V >/dev/null 2>&1 \
    || die "не вдалося відновити virtualenv для $APP_NAME"
fi

# --- 3. Резервна копія -----------------------------------------------------
BACKUP_DIR="$BACKUP_ROOT/$(date +%Y%m%d-%H%M%S)-$CURRENT_VERSION"
[ -e "$BACKUP_DIR" ] && BACKUP_DIR="$BACKUP_DIR-$$"
info "Резервна копія: $BACKUP_DIR"
mkdir -p "$BACKUP_DIR"
chmod 0700 "$BACKUP_ROOT" "$BACKUP_DIR"
cp -a "$INSTALL_DIR/app" "$BACKUP_DIR/app"
for f in requirements.txt VERSION; do [ -f "$INSTALL_DIR/$f" ] && cp -a "$INSTALL_DIR/$f" "$BACKUP_DIR/$f"; done
[ -f "$UNIT_FILE" ] && cp -a "$UNIT_FILE" "$BACKUP_DIR/mirrorbox.service"
"$INSTALL_DIR/venv/bin/python" -m pip freeze > "$BACKUP_DIR/freeze.txt" 2>/dev/null || true

# --- 4. Staging і заміна коду (конфігурація та дані не чіпаються) ----------
info "Підготовка нової версії"
rm -rf "$INSTALL_DIR/app.new"
cp -a "$NEW_SRC/app" "$INSTALL_DIR/app.new"
STATE="swapped"
mv "$INSTALL_DIR/app" "$INSTALL_DIR/app.old"
mv "$INSTALL_DIR/app.new" "$INSTALL_DIR/app"
rm -rf "$INSTALL_DIR/app.old"

mkdir -p "$INSTALL_DIR/scripts"
for f in requirements.txt VERSION; do
  [ -f "$NEW_SRC/$f" ] || die "у новій версії відсутній runtime-файл $f"
  install -m 0640 "$NEW_SRC/$f" "$INSTALL_DIR/$f.tmp"
  mv -f "$INSTALL_DIR/$f.tmp" "$INSTALL_DIR/$f"
done
# Atomically replace the updater currently running; don't deploy installer/docs.
for f in update.sh uninstall.sh; do
  [ -f "$NEW_SRC/$f" ] || die "у новій версії відсутній $f"
  install -m 0550 "$NEW_SRC/$f" "$INSTALL_DIR/$f.tmp"
  mv -f "$INSTALL_DIR/$f.tmp" "$INSTALL_DIR/$f"
done
install -m 0644 "$NEW_SRC/scripts/mirrorbox.service" "$INSTALL_DIR/scripts/mirrorbox.service"
# Remove known legacy artifacts from previous installer layouts only.
rm -f "$INSTALL_DIR/install.sh" "$INSTALL_DIR/README.md" "$INSTALL_DIR/settings.example.json"
chown -R "$APP_NAME:$APP_NAME" "$INSTALL_DIR"
find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
find "$INSTALL_DIR" -type f -exec chmod 0640 {} +
find "$INSTALL_DIR/venv" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/venv" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/app" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/app" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/scripts" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/scripts" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0550 {} +
chmod 0550 "$INSTALL_DIR/update.sh" "$INSTALL_DIR/uninstall.sh"
[ -x "$INSTALL_DIR/venv/bin/python" ] || die "Python у virtualenv не має права виконання"

# --- 5. Залежності, unit, перезапуск ---------------------------------------
info "Оновлення залежностей"
"$INSTALL_DIR/venv/bin/python" -m pip install --quiet --no-cache-dir -r "$INSTALL_DIR/requirements.txt"
# pip may create root-owned files; restore the agreed runtime ownership and modes.
chown -R "$APP_NAME:$APP_NAME" "$INSTALL_DIR"
find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
find "$INSTALL_DIR" -type f -exec chmod 0640 {} +
find "$INSTALL_DIR/venv" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/venv" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/app" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/app" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/scripts" -type d -exec chmod 0550 {} +
find "$INSTALL_DIR/scripts" -type f -exec chmod 0440 {} +
find "$INSTALL_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0550 {} +
chmod 0550 "$INSTALL_DIR/update.sh" "$INSTALL_DIR/uninstall.sh"
chown "$APP_NAME:$APP_NAME" "$CONFIG_DIR" "$CONFIG_FILE" 2>/dev/null || true
chmod 0750 "$CONFIG_DIR" 2>/dev/null || true
chmod 0640 "$CONFIG_FILE" 2>/dev/null || true

info "Оновлення systemd unit"
install -m 0644 "$INSTALL_DIR/scripts/mirrorbox.service" "$UNIT_FILE"
systemctl daemon-reload
systemctl restart "$APP_NAME"

info "Перевірка запуску служби"
if ! health_check; then
  show_diagnostics
  die "нова версія не запустилась"   # on_exit виконає відкат
fi
STATE="done"

# --- 6. Очищення старих резервних копій ------------------------------------
if [ -d "$BACKUP_ROOT" ]; then
  # shellcheck disable=SC2012
  ls -1dt "$BACKUP_ROOT"/*/ 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)) | while read -r old; do rm -rf "$old"; done
fi

info "MirrorBox оновлено: $CURRENT_VERSION -> $NEW_VERSION (служба працює)"
