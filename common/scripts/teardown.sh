#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
bash "$SCRIPT_DIR/kill.sh"
echo "[teardown] removing local runtime artifacts (keeping seed sources)"
rm -rf "$ROOT/.run" "$ROOT/data/memory"/* "$ROOT/data/index"/* 2>/dev/null || true
echo "[teardown] done — re-run scripts/seed_data.sh before start"
