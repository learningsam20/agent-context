#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export CLOUD_TARGET=gcp
exec "$ROOT/common/scripts/resume.sh" "$@"
