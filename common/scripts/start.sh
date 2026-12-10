#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
cd "$ROOT"

if is_running agent-api && is_running sample-apis && is_running chat-ui; then
  echo "[start] stack already healthy — idempotent no-op"
  exit 0
fi

echo "[start] seeding index"
bash "$ROOT/scripts/seed_data.sh"

ensure_venv() {
  local app="$1"
  shift
  if [[ ! -d "$ROOT/apps/$app/.venv" ]]; then
    python3 -m venv "$ROOT/apps/$app/.venv"
  fi
  # shellcheck disable=SC1091
  source "$ROOT/apps/$app/.venv/bin/activate"
  pip install -q --upgrade pip
  pip install -q -e "$ROOT/apps/shared"
  pip install -q "$@"
  deactivate
}

ensure_venv sample-apis fastapi "uvicorn[standard]"
ensure_venv agent-api fastapi "uvicorn[standard]" httpx langgraph langchain-core azure-identity azure-keyvault-secrets boto3 "langsmith>=0.16.10"

if ! is_running sample-apis; then
  echo "[start] sample-apis :$SAMPLE_API_PORT"
  (
    # shellcheck disable=SC1091
    source "$ROOT/apps/sample-apis/.venv/bin/activate"
    cd "$ROOT/apps/sample-apis"
    export PYTHONPATH="$ROOT/apps/shared"
    nohup uvicorn main:app --host 0.0.0.0 --port "$SAMPLE_API_PORT" >"$RUN_DIR/sample-apis.log" 2>&1 &
    save_pid sample-apis $!
  )
fi

if ! is_running agent-api; then
  echo "[start] agent-api :$AGENT_API_PORT"
  (
    # shellcheck disable=SC1091
    source "$ROOT/apps/agent-api/.venv/bin/activate"
    cd "$ROOT/apps/agent-api"
    export PYTHONPATH="$ROOT/apps/shared"
    nohup uvicorn main:app --host 0.0.0.0 --port "$AGENT_API_PORT" >"$RUN_DIR/agent-api.log" 2>&1 &
    save_pid agent-api $!
  )
fi

if ! is_running chat-ui; then
  echo "[start] chat-ui :$CHAT_UI_PORT"
  (
    cd "$ROOT/apps/chat-ui"
    if [[ ! -d node_modules ]]; then
      npm install
    fi
    export VITE_AGENT_API_URL="${AGENT_API_URL:-http://localhost:$AGENT_API_PORT}"
    nohup npm run dev -- --port "$CHAT_UI_PORT" --strictPort >"$RUN_DIR/chat-ui.log" 2>&1 &
    save_pid chat-ui $!
  )
fi

sleep 2
echo "[start] UI     http://localhost:$CHAT_UI_PORT"
echo "[start] Agent  http://localhost:$AGENT_API_PORT/health"
echo "[start] Sample http://localhost:$SAMPLE_API_PORT/health"
echo "[start] Demo users: engineer/engineer-pass · manager/manager-pass"
