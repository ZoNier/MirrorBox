#!/usr/bin/env bash
# MirrorBox — встановлення на Debian 12/13 та Armbian.
# Використання:  sudo bash install.sh
set -Eeuo pipefail

APP_NAME="mirrorbox"
INSTALL_DIR="${MIRRORBOX_INSTALL_DIR:-/opt/mirrorbox}"
CONFIG_DIR="${MIRRORBOX_CONFIG_DIR:-/etc/mirrorbox}"
CONFIG_FILE="$CONFIG_DIR/settings.json"
UNIT_FILE="${MIRRORBOX_UNIT_PATH:-/etc/systemd/system/mirrorbox.service}"
SERVICE_USER="mirrorbox"
REPO="${MIRRORBOX_REPO:-ZoNier/MirrorBox}"
REF="${MIRRORBOX_REF:-main}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR=""

c_red=$'\033[31m'; c_grn=$'\033[32m'; c_yel=$'\033[33m'; c_off=$'\033[0m'
[ -t 1 ] || { c_red=""; c_grn=""; c_yel=""; c_off=""; }
info() { echo "${c_grn}==>${c_off} $*"; }
warn() { echo "${c_yel}!!${c_off} $*" >&2; }
die()  { echo "${c_red}ПОМИЛКА:${c_off} $*" >&2; exit 1; }

cleanup() { [ -n "$TMP_DIR" ] && rm -rf "$TMP_DIR"; return 0; }
on_error() {
  local code=$? line=$1
  echo "${c_red}Встановлення перервано (рядок $line, код $code).${c_off}" >&2
  if command -v systemctl >/dev/null 2>&1 && [ -f "$UNIT_FILE" ]; then
    systemctl --no-pager status "$APP_NAME" 2>&1 | tail -n 15 >&2 || true
    journalctl -u "$APP_NAME" -n 30 --no-pager 2>&1 >&2 || true
  fi
  exit "$code"
}
trap 'on_error $LINENO' ERR
trap cleanup EXIT

[ "$(id -u)" -eq 0 ] || die "потрібні права root. Запустіть: sudo bash install.sh"
[ "$INSTALL_DIR" = "/opt/mirrorbox" ] || die "підтримується лише INSTALL_DIR=/opt/mirrorbox"
[ "$CONFIG_DIR" = "/etc/mirrorbox" ] || die "підтримується лише CONFIG_DIR=/etc/mirrorbox"
[ "$UNIT_FILE" = "/etc/systemd/system/mirrorbox.service" ] || die "підтримується лише стандартний systemd unit"

# --- Перевірка ОС -----------------------------------------------------------
check_os() {
  [ -r /etc/os-release ] || die "не вдалося визначити ОС (/etc/os-release відсутній)"
  # shellcheck disable=SC1091
  . /etc/os-release
  local ok=0
  if [ -f /etc/armbian-release ] || [ "${ID:-}" = "armbian" ]; then
    ok=1
  elif [ "${ID:-}" = "debian" ]; then
    case "${VERSION_ID:-}" in 12|13) ok=1 ;; esac
  fi
  if [ "$ok" -ne 1 ]; then
    if [ "${MIRRORBOX_FORCE:-0}" = "1" ]; then
      warn "непідтримувана ОС (${PRETTY_NAME:-?}), продовжуємо через MIRRORBOX_FORCE=1"
    else
      die "підтримуються Debian 12/13 та Armbian (виявлено: ${PRETTY_NAME:-невідомо}). Для примусового запуску: MIRRORBOX_FORCE=1"
    fi
  fi
  command -v systemctl >/dev/null 2>&1 || die "systemd не знайдено"
  info "ОС: ${PRETTY_NAME:-?}"
}

# --- Пакети -----------------------------------------------------------------
install_packages() {
  info "Встановлення системних пакетів"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 python3-venv python3-pip ca-certificates curl tar >/dev/null
  python3 - <<'PY' || die "потрібен Python 3.11+ (на цій системі: $(python3 -V 2>&1))"
import sys
sys.exit(0 if sys.version_info >= (3, 11) else 1)
PY
  info "Python: $(python3 -V)"
}

# --- Джерело коду -----------------------------------------------------------
SRC_DIR=""
locate_source() {
  if [ -f "$SCRIPT_DIR/app/run.py" ] && [ -f "$SCRIPT_DIR/requirements.txt" ]; then
    SRC_DIR="$SCRIPT_DIR"
    info "Джерело: локальний каталог $SRC_DIR"
    return
  fi
  info "Завантаження MirrorBox ($REPO@$REF) з GitHub"
  TMP_DIR="$(mktemp -d)"
  curl -fsSL --retry 3 "https://github.com/$REPO/archive/$REF.tar.gz" -o "$TMP_DIR/src.tar.gz" \
    || die "не вдалося завантажити архів з GitHub"
  tar -xzf "$TMP_DIR/src.tar.gz" -C "$TMP_DIR"
  SRC_DIR="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  [ -f "$SRC_DIR/app/run.py" ] || die "в архіві немає app/run.py — неочікувана структура"
}

# --- Користувач -------------------------------------------------------------
create_user() {
  if ! getent group "$SERVICE_USER" >/dev/null 2>&1; then
    groupadd --system "$SERVICE_USER"
  fi
  if id -u "$SERVICE_USER" >/dev/null 2>&1; then
    info "Користувач $SERVICE_USER вже існує"
  else
    info "Створення системного користувача $SERVICE_USER"
    useradd --system --gid "$SERVICE_USER" --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$SERVICE_USER"
  fi
}

# --- Розгортання ------------------------------------------------------------
deploy_files() {
  info "Розгортання в $INSTALL_DIR"
  mkdir -p "$INSTALL_DIR"
  rm -rf "$INSTALL_DIR/app.new"
  cp -a "$SRC_DIR/app" "$INSTALL_DIR/app.new"
  find "$INSTALL_DIR/app.new" -name '__pycache__' -type d -prune -exec rm -rf {} +
  rm -rf "$INSTALL_DIR/app.old"
  [ -d "$INSTALL_DIR/app" ] && mv "$INSTALL_DIR/app" "$INSTALL_DIR/app.old"
  mv "$INSTALL_DIR/app.new" "$INSTALL_DIR/app"
  rm -rf "$INSTALL_DIR/app.old"
  mkdir -p "$INSTALL_DIR/scripts"
  # Only runtime files belong in /opt/mirrorbox. Installer, README and example
  # configuration remain in the source repository, not in the deployed runtime.
  for f in requirements.txt VERSION; do
    [ -f "$SRC_DIR/$f" ] && install -m 0644 "$SRC_DIR/$f" "$INSTALL_DIR/$f"
  done
  install -m 0550 "$SRC_DIR/update.sh" "$INSTALL_DIR/update.sh"
  install -m 0550 "$SRC_DIR/uninstall.sh" "$INSTALL_DIR/uninstall.sh"
  install -m 0644 "$SRC_DIR/scripts/mirrorbox.service" "$INSTALL_DIR/scripts/mirrorbox.service"
  # Remove only known obsolete deployment artifacts from earlier releases.
  rm -f "$INSTALL_DIR/install.sh" "$INSTALL_DIR/README.md" "$INSTALL_DIR/settings.example.json"
  # Ensure an existing root-owned /opt tree is traversable by the service user
  # before checking/rebuilding its virtualenv.
  chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
  find "$INSTALL_DIR" -type d -exec chmod 0750 {} +
  find "$INSTALL_DIR" -type f -exec chmod 0640 {} +
  find "$INSTALL_DIR/venv" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/venv" -type f -exec chmod 0440 {} +
  find "$INSTALL_DIR/app" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/app" -type f -exec chmod 0440 {} +
  find "$INSTALL_DIR/scripts" -type d -exec chmod 0550 {} +
  find "$INSTALL_DIR/scripts" -type f -exec chmod 0440 {} +
  chmod 0550 "$INSTALL_DIR/update.sh" "$INSTALL_DIR/uninstall.sh"
}

set_runtime_permissions() {
  # Normalize only the runtime tree, after the virtualenv has been created.
  # Symlinks are never chmod'ed: their targets may be system Python binaries.
  chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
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
  runuser -u "$SERVICE_USER" -- "$INSTALL_DIR/venv/bin/python" -V >/dev/null 2>&1 \
    || die "mirrorbox не може виконати Python у virtualenv (перевірка runuser завершилась помилкою)"
}

setup_venv() {
  info "Налаштування virtualenv і Python-залежностей"
  # Repair a previously damaged or root-only interpreter by rebuilding the
  # virtualenv with copied executables. This avoids chmod on system Python.
  if [ -x "$INSTALL_DIR/venv/bin/python" ] &&
     runuser -u "$SERVICE_USER" -- "$INSTALL_DIR/venv/bin/python" -V >/dev/null 2>&1; then
    info "Використовуємо наявний virtualenv"
  else
    [ ! -e "$INSTALL_DIR/venv" ] || rm -rf -- "$INSTALL_DIR/venv"
    python3 -m venv --copies "$INSTALL_DIR/venv"
  fi
  "$INSTALL_DIR/venv/bin/python" -m pip install --quiet --upgrade pip
  "$INSTALL_DIR/venv/bin/python" -m pip install --quiet --no-cache-dir -r "$INSTALL_DIR/requirements.txt"
}

# --- Конфігурація -----------------------------------------------------------
setup_config() {
  mkdir -p "$CONFIG_DIR"
  if [ -f "$CONFIG_FILE" ]; then
    info "Конфігурація $CONFIG_FILE вже існує — не змінюється"
  else
    info "Створення конфігурації $CONFIG_FILE"
    install -m 0640 "$SRC_DIR/settings.example.json" "$CONFIG_FILE"
  fi
  chown "$SERVICE_USER:$SERVICE_USER" "$CONFIG_DIR" "$CONFIG_FILE"
  chmod 0750 "$CONFIG_DIR"
  chmod 0640 "$CONFIG_FILE"
}

config_value() {  # config_value <section> <key> <default>
  python3 - "$CONFIG_FILE" "$1" "$2" "$3" <<'PY'
import json, sys
path, section, key, default = sys.argv[1:5]
try:
    print(json.load(open(path)).get(section, {}).get(key, default))
except Exception:
    print(default)
PY
}

setup_root_dir() {
  local root
  root="$(config_value filesystem root_directory /mnt/mirrorbox)"
  case "$root" in /*) ;; *) die "filesystem.root_directory у $CONFIG_FILE має бути абсолютним шляхом" ;; esac
  if [ -d "$root" ]; then
    info "Кореневий каталог даних $root вже існує — права не змінюються"
  else
    info "Створення кореневого каталогу даних $root"
    mkdir -p "$root"
    chown root:"$SERVICE_USER" "$root"
    chmod 0750 "$root"
  fi
}

# --- systemd ----------------------------------------------------------------
install_unit() {
  info "Встановлення systemd unit"
  install -m 0644 "$INSTALL_DIR/scripts/mirrorbox.service" "$UNIT_FILE"
  systemctl daemon-reload
  systemctl enable "$APP_NAME" >/dev/null 2>&1
  systemctl restart "$APP_NAME"
}

health_check() {
  local host port url
  host="$(config_value app host 127.0.0.1)"; port="$(config_value app port 8765)"
  case "$host" in 0.0.0.0|""|"::") host="127.0.0.1" ;; esac
  case "$host" in *:*) host="[$host]" ;; esac
  url="http://$host:$port/healthz"
  info "Перевірка служби: $url"
  for _ in $(seq 1 25); do
    if systemctl is-active --quiet "$APP_NAME" && curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

main() {
  check_os
  install_packages
  locate_source
  create_user
  deploy_files
  setup_venv
  set_runtime_permissions
  setup_config
  setup_root_dir
  install_unit
  if ! health_check; then
    echo "${c_red}Служба не запустилась.${c_off}" >&2
    systemctl --no-pager status "$APP_NAME" >&2 || true
    journalctl -u "$APP_NAME" -n 40 --no-pager >&2 || true
    exit 1
  fi
  local host port root
  host="$(config_value app host 127.0.0.1)"; port="$(config_value app port 8765)"
  root="$(config_value filesystem root_directory /mnt/mirrorbox)"
  echo
  info "MirrorBox $(cat "$INSTALL_DIR/VERSION" 2>/dev/null) встановлено та працює"
  echo "    Адреса:       http://$host:$port/"
  echo "    Конфігурація: $CONFIG_FILE"
  echo "    Каталог:      $root (лише читання)"
  echo "    Логи:         journalctl -u $APP_NAME -f"
  echo "    Оновлення:    sudo bash $INSTALL_DIR/update.sh"
}
main "$@"
