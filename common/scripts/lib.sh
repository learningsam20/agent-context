#!/usr/bin/env bash
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# CLI/export wins over .env (so ./azure/scripts/start.sh can force CLOUD_TARGET=azure)
_PRESERVE_CLOUD_TARGET="${CLOUD_TARGET:-}"
# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a
if [[ -n "${_PRESERVE_CLOUD_TARGET}" ]]; then
  export CLOUD_TARGET="${_PRESERVE_CLOUD_TARGET}"
fi
unset _PRESERVE_CLOUD_TARGET

CHAT_UI_PORT="${CHAT_UI_PORT:-5776}"
SAMPLE_API_PORT="${SAMPLE_API_PORT:-5786}"
AGENT_API_PORT="${AGENT_API_PORT:-5787}"
KEYCLOAK_PORT="${KEYCLOAK_PORT:-5788}"
RUN_DIR="$ROOT/.run"
mkdir -p "$RUN_DIR"

pid_file() { echo "$RUN_DIR/$1.pid"; }

is_running() {
  local f
  f="$(pid_file "$1")"
  [[ -f "$f" ]] || return 1
  local pid
  pid="$(cat "$f")"
  kill -0 "$pid" 2>/dev/null
}

save_pid() { echo "$2" >"$(pid_file "$1")"; }

stop_pid() {
  local name="$1"
  local f
  f="$(pid_file "$name")"
  if [[ -f "$f" ]]; then
    local pid
    pid="$(cat "$f")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      sleep 0.5
      kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$f"
  fi
}
