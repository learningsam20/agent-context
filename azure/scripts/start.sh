#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/azure/.generated/env"

# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a

export CLOUD_TARGET=azure
export AZURE_REQUIRE_CLOUD_SERVICES="${AZURE_REQUIRE_CLOUD_SERVICES:-true}"

# Dynamic provisioned values override placeholders in .env
if [[ -f "$GEN" ]]; then
  echo "[azure] loading provisioned env from azure/.generated/env"
  # shellcheck disable=SC1090
  set -a && source "$GEN" && set +a
  export CLOUD_TARGET=azure
else
  echo "[azure] ERROR: azure/.generated/env missing — run ./azure/scripts/provision.sh first" >&2
  exit 1
fi

# Prefer live admin key from Azure CLI over stale generated secret (no local fallback)
if command -v az >/dev/null 2>&1 && [[ -n "${AZURE_SEARCH_ENDPOINT:-}" ]]; then
  _svc="$(basename "${AZURE_SEARCH_ENDPOINT}" .search.windows.net)"
  _svc="${_svc#https://}"
  if KEY_LIVE="$(az search admin-key show -g "${AZURE_RESOURCE_GROUP:-}" --service-name "$_svc" --query primaryKey -o tsv 2>/dev/null)"; then
    export AZURE_SEARCH_API_KEY="$KEY_LIVE"
  fi
fi

# Foundry project endpoint (memory) — must be a Memory-supported region (not eastus)
export FOUNDRY_PROJECT_ENDPOINT="${FOUNDRY_PROJECT_ENDPOINT:-}"
export FOUNDRY_MEMORY_STORE_NAME="${FOUNDRY_MEMORY_STORE_NAME:-agent-context-memory}"
export FOUNDRY_LOCATION="${FOUNDRY_LOCATION:-eastus2}"
export AZURE_FOUNDRY_IQ_KB="${AZURE_FOUNDRY_IQ_KB:-agent-context-kb}"
export AZURE_FOUNDRY_IQ_KS="${AZURE_FOUNDRY_IQ_KS:-agent-context-ks}"

if [[ -z "${FOUNDRY_PROJECT_ENDPOINT}" ]]; then
  echo "[azure] WARN: FOUNDRY_PROJECT_ENDPOINT unset — run ./azure/scripts/setup-foundry-project.sh" >&2
  echo "[azure]       Memory stores require eastus2 (eastus is unsupported)." >&2
fi

echo "[azure] CLOUD_TARGET=azure UI :${CHAT_UI_PORT:-5776} agent :${AGENT_API_PORT:-5787}"
echo "[azure] Foundry IQ kb=${AZURE_FOUNDRY_IQ_KB} search=${AZURE_SEARCH_ENDPOINT:-unset}"
echo "[azure] Foundry memory project=${FOUNDRY_PROJECT_ENDPOINT:-unset} region=${FOUNDRY_LOCATION}"

# Always bounce agent-api so newly loaded Foundry/Search env is applied.
# common/scripts/start.sh is idempotent and would otherwise no-op on a healthy stack.
echo "[azure] restarting agent-api with provisioned Azure env…"
bash "$ROOT/common/scripts/kill.sh" agent-api >/dev/null 2>&1 || true
# Ensure child start inherits our exports (CLOUD_TARGET, FOUNDRY_*, AZURE_*)
exec "$ROOT/common/scripts/start.sh" "$@"
