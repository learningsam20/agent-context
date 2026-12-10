#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export CLOUD_TARGET=azure
exec "$ROOT/common/scripts/teardown.sh" "$@"
