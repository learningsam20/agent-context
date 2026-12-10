#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
echo "[kill] force abort"
for name in chat-ui agent-api sample-apis; do
  f="$(pid_file "$name")"
  if [[ -f "$f" ]]; then
    pid="$(cat "$f")"
    kill -9 "$pid" 2>/dev/null || true
    rm -f "$f"
  fi
done
# Also free ports if orphans remain
for p in "$CHAT_UI_PORT" "$AGENT_API_PORT" "$SAMPLE_API_PORT"; do
  if command -v lsof >/dev/null 2>&1; then
    lsof -ti ":$p" | xargs kill -9 2>/dev/null || true
  fi
done
echo "[kill] done"
