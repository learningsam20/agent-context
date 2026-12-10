#!/usr/bin/env bash
# Create the AI Search index schema used by the Azure provider (idempotent).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/azure/.generated/env"
[[ -f "$GEN" ]] || { echo "Run azure/scripts/provision.sh first" >&2; exit 1; }
# shellcheck disable=SC1090
set -a && source "$GEN" && set +a

INDEX="${AZURE_SEARCH_INDEX:-agent-context-chunks}"
API="${AZURE_SEARCH_ENDPOINT%/}/indexes/${INDEX}?api-version=2023-11-01"

BODY=$(cat <<'JSON'
{
  "name": "INDEX_NAME_PLACEHOLDER",
  "fields": [
    { "name": "id", "type": "Edm.String", "key": true, "filterable": true },
    { "name": "chunk_id", "type": "Edm.String", "filterable": true, "searchable": true },
    { "name": "source_id", "type": "Edm.String", "filterable": true, "searchable": true },
    { "name": "title", "type": "Edm.String", "searchable": true },
    { "name": "uri", "type": "Edm.String", "filterable": true },
    { "name": "text", "type": "Edm.String", "searchable": true },
    { "name": "kind", "type": "Edm.String", "filterable": true, "facetable": true },
    { "name": "kb_or_policy_id", "type": "Edm.String", "filterable": true, "facetable": true }
  ]
}
JSON
)
BODY="${BODY//INDEX_NAME_PLACEHOLDER/$INDEX}"

CODE=$(curl -s -o /tmp/acs-index.json -w "%{http_code}" \
  -H "Content-Type: application/json" \
  -H "api-key: ${AZURE_SEARCH_API_KEY}" \
  "$API")

if [[ "$CODE" == "200" ]]; then
  echo "[index] exists: $INDEX"
  exit 0
fi

echo "[index] creating $INDEX"
curl -sS -X PUT \
  -H "Content-Type: application/json" \
  -H "api-key: ${AZURE_SEARCH_API_KEY}" \
  -d "$BODY" \
  "$API" | head -c 400
echo
echo "[index] done"
