#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a
# shellcheck disable=SC1090
[[ -f "$ROOT/aws/.generated/env" ]] && set -a && source "$ROOT/aws/.generated/env" && set +a

PY=python3
if [[ -x "$ROOT/apps/agent-api/.venv/bin/python" ]]; then
  PY="$ROOT/apps/agent-api/.venv/bin/python"
  "$PY" -c "import boto3" 2>/dev/null || "$ROOT/apps/agent-api/.venv/bin/pip" install -q boto3
  "$PY" -c "import opensearchpy" 2>/dev/null || \
    "$ROOT/apps/agent-api/.venv/bin/pip" install -q opensearch-py requests-aws4auth
fi
exec "$PY" "$ROOT/aws/scripts/setup_bedrock_kb.py"
