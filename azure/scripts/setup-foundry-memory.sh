#!/usr/bin/env bash
# Create Foundry Agent Service memory store (requires Foundry User on the project).
set -euo pipefail
PROJECT="${FOUNDRY_PROJECT_ENDPOINT:-https://aifagentctxgj45.services.ai.azure.com/api/projects/agentctx}"
STORE="${FOUNDRY_MEMORY_STORE_NAME:-agent-context-memory}"
API_VERSION="${FOUNDRY_MEMORY_API_VERSION:-2025-11-15-preview}"
CHAT_DEPLOY="${MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME:-memory-chat}"
EMBED_DEPLOY="${MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME:-text-embedding-3-small}"

TOKEN="$(az account get-access-token --resource https://ai.azure.com --query accessToken -o tsv)"
echo "[foundry-memory] creating store $STORE on $PROJECT"
CODE=$(curl -s -o /tmp/foundry-memory.json -w "%{http_code}" -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Foundry-Features: MemoryStores=V1Preview" \
  "${PROJECT}/memory_stores?api-version=${API_VERSION}" \
  -d "{
    \"name\": \"${STORE}\",
    \"description\": \"Agent Context memory: long-term, short-term, episodic, factual, procedural\",
    \"definition\": {
      \"kind\": \"default\",
      \"chat_model\": \"${CHAT_DEPLOY}\",
      \"embedding_model\": \"${EMBED_DEPLOY}\",
      \"options\": {
        \"chat_summary_enabled\": true,
        \"user_profile_enabled\": true,
        \"procedural_memory_enabled\": true,
        \"default_ttl_seconds\": 2592000
      }
    }
  }")
echo "HTTP $CODE"
head -c 800 /tmp/foundry-memory.json; echo
if [[ "$CODE" != "200" && "$CODE" != "201" ]]; then
  echo "[foundry-memory] If 403: in Azure Portal open the Foundry project → Access control → add yourself Foundry User / Foundry Owner, wait ~10m, re-run." >&2
  exit 1
fi
echo "[foundry-memory] ok"
