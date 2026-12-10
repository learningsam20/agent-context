#!/usr/bin/env bash
# Create Foundry IQ knowledge source + knowledge base on the provisioned AI Search service.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/azure/.generated/env"
[[ -f "$GEN" ]] || { echo "Run provision.sh first" >&2; exit 1; }
# shellcheck disable=SC1090
set -a && source "$GEN" && set +a

EP="${AZURE_SEARCH_ENDPOINT%/}"
IDX="${AZURE_SEARCH_INDEX:-agent-context-chunks}"
KS="${AZURE_FOUNDRY_IQ_KS:-agent-context-ks}"
KB="${AZURE_FOUNDRY_IQ_KB:-agent-context-kb}"

if [[ -z "${AZURE_SEARCH_API_KEY:-}" ]] && command -v az >/dev/null; then
  svc="$(basename "$EP" .search.windows.net)"
  export AZURE_SEARCH_API_KEY="$(az search admin-key show -g "$AZURE_RESOURCE_GROUP" --service-name "$svc" --query primaryKey -o tsv)"
fi

# Ensure semantic config exists on index (required by Foundry IQ)
curl -sS -X PUT -H "Content-Type: application/json" -H "api-key: ${AZURE_SEARCH_API_KEY}" \
  "$EP/indexes/${IDX}?api-version=2026-10-01" \
  -d @- >/dev/null <<JSON
{
  "name": "${IDX}",
  "fields": [
    {"name":"id","type":"Edm.String","key":true,"filterable":true,"retrievable":true},
    {"name":"chunk_id","type":"Edm.String","filterable":true,"searchable":true,"retrievable":true},
    {"name":"source_id","type":"Edm.String","filterable":true,"searchable":true,"retrievable":true},
    {"name":"title","type":"Edm.String","searchable":true,"retrievable":true},
    {"name":"uri","type":"Edm.String","filterable":true,"retrievable":true},
    {"name":"text","type":"Edm.String","searchable":true,"retrievable":true},
    {"name":"kind","type":"Edm.String","filterable":true,"facetable":true,"retrievable":true},
    {"name":"kb_or_policy_id","type":"Edm.String","filterable":true,"facetable":true,"retrievable":true}
  ],
  "semantic": {"configurations": [{"name": "default", "prioritizedFields": {
    "titleField": {"fieldName": "title"},
    "prioritizedContentFields": [{"fieldName": "text"}],
    "prioritizedKeywordsFields": [{"fieldName": "kb_or_policy_id"}]
  }}]}
}
JSON

curl -sS -o /dev/null -w "KS %{http_code}\n" -X PUT -H "Content-Type: application/json" -H "api-key: ${AZURE_SEARCH_API_KEY}" -H "Prefer: return=representation" \
  "$EP/knowledgesources/${KS}?api-version=2026-10-01" \
  -d "{\"name\":\"${KS}\",\"kind\":\"searchIndex\",\"description\":\"Seeded policies and KBs\",\"searchIndexParameters\":{\"searchIndexName\":\"${IDX}\",\"semanticConfigurationName\":\"default\",\"sourceDataFields\":[{\"name\":\"text\"},{\"name\":\"title\"},{\"name\":\"source_id\"},{\"name\":\"kb_or_policy_id\"},{\"name\":\"uri\"},{\"name\":\"kind\"}]}}"

curl -sS -o /dev/null -w "KB %{http_code}\n" -X PUT -H "Content-Type: application/json" -H "api-key: ${AZURE_SEARCH_API_KEY}" -H "Prefer: return=representation" \
  "$EP/knowledgebases('${KB}')?api-version=2026-10-01" \
  -d "{\"name\":\"${KB}\",\"knowledgeSources\":[{\"name\":\"${KS}\"}],\"retrievalReasoningEffort\":{\"kind\":\"minimal\"},\"outputMode\":\"extractiveData\"}"

echo "[foundry-iq] ready: $EP knowledgebases/$KB"
