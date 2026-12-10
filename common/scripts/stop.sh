#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
echo "[stop] graceful stop"
for name in chat-ui agent-api sample-apis; do
  stop_pid "$name"
done
echo "[stop] done"
