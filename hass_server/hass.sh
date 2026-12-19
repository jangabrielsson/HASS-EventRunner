#!/usr/bin/env bash
#
# hass.sh — Run Home Assistant as a disposable test environment on macOS
# using Apple's `container` command-line tool.
#
# Usage:
#   ./hass.sh                 start Home Assistant (pull image + create/start + wait until ready)
#   ./hass.sh up              same as the default
#   ./hass.sh down            stop the container (config is kept)
#   ./hass.sh restart         stop, then start again
#   ./hass.sh logs [-f]       show recent logs (add -f to follow)
#   ./hass.sh shell           open a shell inside the running container
#   ./hass.sh status          show container state, config dir and web URL
#   ./hass.sh reset           stop and remove the container (config is kept)
#   ./hass.sh reset --wipe    also delete the config directory (asks for confirmation)
#
# Configuration (override via environment variables):
#   HASS_IMAGE       image reference        default: ghcr.io/home-assistant/home-assistant:stable
#   HASS_NAME        container name         default: hass
#   HASS_PORT        host HTTP port         default: 8123
#   HASS_MEMORY      container memory limit default: 2G
#   HASS_CONFIG_DIR  bind-mounted config    default: ./config next to this script
#   TZ               container timezone     default: the host timezone
#   HASS_WAIT_TIMEOUT seconds to wait for HA to accept HTTP (default: 180)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

IMAGE="${HASS_IMAGE:-ghcr.io/home-assistant/home-assistant:stable}"
NAME="${HASS_NAME:-hass}"
PORT="${HASS_PORT:-8123}"
MEMORY="${HASS_MEMORY:-2G}"
CONFIG_DIR="${HASS_CONFIG_DIR:-$SCRIPT_DIR/config}"
# Host timezone (e.g. /var/db/timezone/zoneinfo/Europe/Stockholm -> Europe/Stockholm).
TZ="${TZ:-$(readlink /etc/localtime 2>/dev/null | sed 's#.*/zoneinfo/##')}"
TZ="${TZ:-Etc/UTC}"
WAIT_TIMEOUT="${HASS_WAIT_TIMEOUT:-180}"

URL="http://localhost:${PORT}"

log()  { printf '\033[1;34m[hass]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[hass]\033[0m %s\n' "$*" >&2; exit 1; }

command -v container >/dev/null 2>&1 || fail "'container' CLI not found. Install Apple's container tool first."

# `container list -q` lists running containers; `-a` also includes stopped ones.
# We pass `--name`, so the container ID equals $NAME.
container_exists()  { container list --all --quiet 2>/dev/null | grep -qx "$NAME"; }
container_running() { container list --quiet 2>/dev/null | grep -qx "$NAME"; }

usage() {
  sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'
}

wait_ready() {
  log "Waiting for Home Assistant to accept HTTP (first boot can take a couple of minutes)..."
  local i=0 code
  while [ "$i" -lt "$WAIT_TIMEOUT" ]; do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$URL/" 2>/dev/null || true)"
    case "$code" in
      200|301|302|303|401)
        log "Home Assistant is up: $URL"
        log "Open $URL in a browser to complete onboarding (first run) or log in."
        return 0
        ;;
    esac
    i=$((i + 2))
    sleep 2
  done
  log "Timed out waiting for Home Assistant. Check logs with: $0 logs"
  return 1
}

up() {
  mkdir -p "$CONFIG_DIR"

  if ! container image inspect "$IMAGE" >/dev/null 2>&1; then
    log "Pulling image $IMAGE (first pull downloads ~1.3 GB)..."
    container image pull "$IMAGE"
  fi

  if container_running; then
    log "Container '$NAME' is already running."
    log "Home Assistant: $URL"
    return 0
  fi

  if container_exists; then
    log "Starting existing container '$NAME'..."
    container start "$NAME"
  else
    log "Creating container '$NAME'"
    log "  config : $CONFIG_DIR"
    log "  port   : $PORT"
    log "  memory : $MEMORY"
    log "  tz     : $TZ"
    container run -d \
      --name "$NAME" \
      -p "${PORT}:8123" \
      -m "$MEMORY" \
      -v "$CONFIG_DIR:/config" \
      -e "TZ=$TZ" \
      "$IMAGE"
  fi

  wait_ready
}

down() {
  if container_running; then
    log "Stopping container '$NAME'..."
    container stop "$NAME"
  else
    log "Container '$NAME' is not running."
  fi
}

restart() {
  down
  up
}

logs() {
  container_exists || fail "Container '$NAME' does not exist. Run '$0 up' first."
  case "${1:-}" in
    -f|--follow) container logs --follow "$NAME" ;;
    *)           container logs -n 200 "$NAME" ;;
  esac
}

shell() {
  container_running || fail "Container '$NAME' is not running. Run '$0 up' first."
  container exec -i -t "$NAME" sh
}

status() {
  if container_running; then
    log "Container '$NAME' is running."
  elif container_exists; then
    log "Container '$NAME' exists but is stopped."
  else
    log "Container '$NAME' does not exist yet. Run '$0 up' to create it."
  fi
  log "Config directory: $CONFIG_DIR"
  log "Web UI:           $URL"
  container list --all 2>/dev/null | grep -E '^(ID|'$NAME')' || true
}

reset() {
  local wipe=0
  [ "${1:-}" = "--wipe" ] && wipe=1

  if container_running; then
    container stop "$NAME"
  fi
  if container_exists; then
    container delete "$NAME"
    log "Removed container '$NAME' (config kept in $CONFIG_DIR)."
  else
    log "No container '$NAME' to remove."
  fi

  if [ "$wipe" = 1 ] && [ -d "$CONFIG_DIR" ]; then
    printf 'This will permanently delete %s and all its contents. Type "yes" to continue: ' "$CONFIG_DIR"
    read -r answer
    if [ "$answer" = "yes" ]; then
      rm -rf "$CONFIG_DIR"
      log "Deleted $CONFIG_DIR."
    else
      log "Keeping config directory."
    fi
  fi
}

cmd="${1:-up}"
case "$cmd" in
  up|start)        up ;;
  down|stop)       down ;;
  restart)         restart ;;
  logs)            logs "${2:-}" ;;
  shell|sh)        shell ;;
  status|ps)       status ;;
  reset|rm)        reset "${2:-}" ;;
  -h|--help|help)  usage; exit 0 ;;
  *)               usage >&2; exit 1 ;;
esac
