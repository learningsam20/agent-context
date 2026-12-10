#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/gcp/.generated/env"
export PATH="${HOME}/google-cloud-sdk/bin:${PATH}"

# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a

export CLOUD_TARGET=gcp
export GCP_REQUIRE_CLOUD_SERVICES="${GCP_REQUIRE_CLOUD_SERVICES:-true}"

if [[ -f "$GEN" ]]; then
  echo "[gcp] loading provisioned env from gcp/.generated/env"
  # shellcheck disable=SC1090
  set -a && source "$GEN" && set +a
  export CLOUD_TARGET=gcp
else
  echo "[gcp] ERROR: gcp/.generated/env missing — run ./gcp/scripts/provision.sh first" >&2
  exit 1
fi

export GCP_PROJECT="${GCP_PROJECT:-${GOOGLE_CLOUD_PROJECT:-}}"
export GCP_LOCATION="${GCP_LOCATION:-${GCP_REGION:-us-central1}}"
export GCP_KNOWLEDGE_BACKEND="${GCP_KNOWLEDGE_BACKEND:-agent-search}"

if [[ -z "${GCP_MEMORY_BANK_ENGINE_ID:-}" ]]; then
  echo "[gcp] WARN: GCP_MEMORY_BANK_ENGINE_ID unset — run ./gcp/scripts/setup-memory-bank.sh" >&2
fi
if [[ -z "${GCP_PROJECT:-}" ]]; then
  echo "[gcp] ERROR: GCP_PROJECT unset" >&2
  exit 1
fi
if [[ "$GCP_KNOWLEDGE_BACKEND" == "agent-search" && -z "${GCP_AGENT_SEARCH_DATA_STORE_ID:-}" ]]; then
  echo "[gcp] WARN: GCP_AGENT_SEARCH_DATA_STORE_ID unset — run ./gcp/scripts/setup-agent-search.sh" >&2
fi

echo "[gcp] CLOUD_TARGET=gcp UI :${CHAT_UI_PORT:-5776} agent :${AGENT_API_PORT:-5787}"
echo "[gcp] project=${GCP_PROJECT} location=${GCP_LOCATION} secrets_prefix=${GCP_SECRETS_PREFIX:-unset}"
echo "[gcp] Memory Bank engine=${GCP_MEMORY_BANK_ENGINE_ID:-unset}"
echo "[gcp] knowledge=${GCP_KNOWLEDGE_BACKEND} data_store=${GCP_AGENT_SEARCH_DATA_STORE_ID:-unset} engine=${GCP_AGENT_SEARCH_ENGINE_ID:-unset}"
echo "[gcp] bucket=${GCP_GCS_KNOWLEDGE_BUCKET:-unset}"

echo "[gcp] restarting agent-api with GCP env…"
bash "$ROOT/common/scripts/kill.sh" agent-api >/dev/null 2>&1 || true
exec "$ROOT/common/scripts/start.sh" "$@"
