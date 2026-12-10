#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# Full cloud teardown (Secret Manager, GCS, Firestore, Memory Bank) then local stop
exec "$ROOT/gcp/scripts/destroy.sh" "$@"
