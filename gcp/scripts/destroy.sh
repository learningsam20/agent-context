#!/usr/bin/env bash
# Destroy GCP Terraform stack + Agent Engine Memory Bank (best-effort).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TF_DIR="$ROOT/gcp/terraform"
GEN="$ROOT/gcp/.generated/env"
export PATH="${HOME}/google-cloud-sdk/bin:${PATH}"

if [[ -f "$ROOT/.env" ]]; then
  # shellcheck disable=SC1091
  set -a && source "$ROOT/.env" && set +a
fi
# shellcheck disable=SC1090
[[ -f "$GEN" ]] && set -a && source "$GEN" && set +a

PROJECT_ID="${GCP_PROJECT:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
LOCATION="${GCP_LOCATION:-${GCP_REGION:-us-central1}}"
export GCP_PROJECT="$PROJECT_ID" GOOGLE_CLOUD_PROJECT="$PROJECT_ID"

TOKEN=$(gcloud auth application-default print-access-token 2>/dev/null || true)

if [[ -n "${GCP_MEMORY_BANK_ENGINE_ID:-}" && -n "$PROJECT_ID" && -n "${TOKEN:-}" ]]; then
  echo "[destroy] deleting Memory Bank / Reasoning Engine ${GCP_MEMORY_BANK_ENGINE_ID}…"
  curl -sS -X DELETE \
    -H "Authorization: Bearer $TOKEN" \
    -H "x-goog-user-project: $PROJECT_ID" \
    "https://${LOCATION}-aiplatform.googleapis.com/v1beta1/projects/${PROJECT_ID}/locations/${LOCATION}/reasoningEngines/${GCP_MEMORY_BANK_ENGINE_ID}" \
    >/dev/null || true
fi

AS_LOC="${GCP_AGENT_SEARCH_LOCATION:-global}"
AS_HOST="https://discoveryengine.googleapis.com"
[[ "$AS_LOC" != "global" ]] && AS_HOST="https://${AS_LOC}-discoveryengine.googleapis.com"
if [[ -n "${GCP_AGENT_SEARCH_ENGINE_ID:-}" && -n "$PROJECT_ID" && -n "${TOKEN:-}" ]]; then
  echo "[destroy] deleting Agent Search engine ${GCP_AGENT_SEARCH_ENGINE_ID}…"
  curl -sS -X DELETE \
    -H "Authorization: Bearer $TOKEN" \
    -H "x-goog-user-project: $PROJECT_ID" \
    "${AS_HOST}/v1/projects/${PROJECT_ID}/locations/${AS_LOC}/collections/default_collection/engines/${GCP_AGENT_SEARCH_ENGINE_ID}" \
    >/dev/null || true
  sleep 5
fi
if [[ -n "${GCP_AGENT_SEARCH_DATA_STORE_ID:-}" && -n "$PROJECT_ID" && -n "${TOKEN:-}" ]]; then
  echo "[destroy] deleting Agent Search data store ${GCP_AGENT_SEARCH_DATA_STORE_ID}…"
  curl -sS -X DELETE \
    -H "Authorization: Bearer $TOKEN" \
    -H "x-goog-user-project: $PROJECT_ID" \
    "${AS_HOST}/v1/projects/${PROJECT_ID}/locations/${AS_LOC}/collections/default_collection/dataStores/${GCP_AGENT_SEARCH_DATA_STORE_ID}" \
    >/dev/null || true
  sleep 8
fi

# Empty knowledge bucket before TF destroy (force_destroy should handle, but be safe)
if [[ -n "${GCP_GCS_KNOWLEDGE_BUCKET:-}" ]]; then
  echo "[destroy] emptying gs://${GCP_GCS_KNOWLEDGE_BUCKET}…"
  gcloud storage rm -r "gs://${GCP_GCS_KNOWLEDGE_BUCKET}/**" 2>/dev/null || true
fi

# Best-effort wipe Firestore collection
if [[ -n "$PROJECT_ID" ]]; then
  COLLECTION="${GCP_FIRESTORE_COLLECTION:-agent_context_chunks}"
  echo "[destroy] wiping Firestore collection ${COLLECTION} (best-effort)…"
  VENV_PY="$ROOT/apps/agent-api/.venv/bin/python"
  PY="${VENV_PY}"
  [[ -x "$PY" ]] || PY=python3
  "$PY" - <<PY || true
import os
try:
    from google.cloud import firestore
    client = firestore.Client(project=os.environ.get("GCP_PROJECT"), database=os.environ.get("GCP_FIRESTORE_DATABASE") or "(default)")
    col = client.collection(os.environ.get("GCP_FIRESTORE_COLLECTION") or "agent_context_chunks")
    deleted = 0
    while True:
        docs = list(col.limit(400).stream())
        if not docs:
            break
        batch = client.batch()
        for d in docs:
            batch.delete(d.reference)
        batch.commit()
        deleted += len(docs)
    print(f"[destroy] deleted {deleted} firestore docs")
except Exception as e:
    print(f"[destroy] firestore wipe skipped: {e}")
PY
fi

if [[ -d "$TF_DIR" ]]; then
  echo "[destroy] terraform destroy in $TF_DIR"
  cd "$TF_DIR"
  if [[ -f terraform.tfstate ]] || [[ -d .terraform ]]; then
    terraform init -input=false >/dev/null
    terraform destroy -auto-approve -input=false \
      -var="project_id=${PROJECT_ID}" \
      -var="region=${LOCATION}" || true
  fi
fi

rm -rf "$ROOT/gcp/.generated"
if [[ -f "$ROOT/.env" ]] && grep -q '^CLOUD_TARGET=gcp' "$ROOT/.env"; then
  sed -i.bak 's/^CLOUD_TARGET=gcp/CLOUD_TARGET=local/' "$ROOT/.env" && rm -f "$ROOT/.env.bak"
fi
bash "$ROOT/common/scripts/teardown.sh" || true
echo "[destroy] done"
