#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/gcp/.generated/env"
export PATH="${HOME}/google-cloud-sdk/bin:${PATH}"
# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a
# shellcheck disable=SC1090
[[ -f "$GEN" ]] && set -a && source "$GEN" && set +a

VENV_PY="$ROOT/apps/agent-api/.venv/bin/python"
if [[ -x "$VENV_PY" ]]; then
  exec "$VENV_PY" "$ROOT/gcp/scripts/setup_agent_search.py"
fi
exec python3 "$ROOT/gcp/scripts/setup_agent_search.py"
