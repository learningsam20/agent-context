#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
echo "[pause] agent/graph workers only"
curl -s -X POST "${AGENT_API_URL:-http://localhost:$AGENT_API_PORT}/admin/pause" || {
  echo "[pause] agent-api not reachable" >&2
  exit 1
}
echo
echo "[pause] done"
