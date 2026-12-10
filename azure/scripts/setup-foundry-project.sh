#!/usr/bin/env bash
# Provision AIServices + Foundry project in a Memory-supported region, deploy
# chat/embedding models, then create the memory store.
#
# Memory stores are NOT available in eastus. Supported US regions include:
#   eastus2, northcentralus, westus, westus2, westus3
# Docs: https://learn.microsoft.com/azure/foundry/agents/concepts/what-is-memory
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN_DIR="$ROOT/azure/.generated"

if [[ -f "$ROOT/.env" ]]; then
  # shellcheck disable=SC1091
  set -a && source "$ROOT/.env" && set +a
fi
if [[ -f "$GEN_DIR/env" ]]; then
  # shellcheck disable=SC1091
  set -a && source "$GEN_DIR/env" && set +a
fi

command -v az >/dev/null || { echo "az CLI required" >&2; exit 1; }

RG="${AZURE_RESOURCE_GROUP:?Set AZURE_RESOURCE_GROUP (or run provision.sh first)}"
# Prefer Memory-capable region; keep Search/KV where they already are.
LOC="${FOUNDRY_LOCATION:-eastus2}"
PREFIX="${FOUNDRY_ACCOUNT_PREFIX:-aifagentctx}"
# Account names: 2-64 chars, lowercase alphanumeric
SUFFIX="${FOUNDRY_ACCOUNT_SUFFIX:-eus2}"
ACCT="${AZURE_AISERVICES_ACCOUNT_OVERRIDE:-${PREFIX}${SUFFIX}}"
PROJECT_NAME="${FOUNDRY_PROJECT_NAME:-agentctx}"
STORE="${FOUNDRY_MEMORY_STORE_NAME:-agent-context-memory}"
CHAT_DEPLOY="${MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME:-memory-chat}"
EMBED_DEPLOY="${MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME:-text-embedding-3-small}"
# gpt-4o-mini@2024-07-18 is deprecated in several regions; prefer gpt-4.1-mini.
CHAT_MODEL="${MEMORY_CHAT_MODEL_NAME:-gpt-4.1-mini}"
CHAT_MODEL_VER="${MEMORY_CHAT_MODEL_VERSION:-2025-04-14}"
EMBED_MODEL="${MEMORY_EMBED_MODEL_NAME:-text-embedding-3-small}"
EMBED_MODEL_VER="${MEMORY_EMBED_MODEL_VERSION:-1}"

echo "[foundry-project] RG=$RG location=$LOC account=$ACCT project=$PROJECT_NAME"

if ! az cognitiveservices account show -g "$RG" -n "$ACCT" &>/dev/null; then
  echo "[foundry-project] creating AIServices account…"
  az cognitiveservices account create \
    --name "$ACCT" \
    --resource-group "$RG" \
    --location "$LOC" \
    --kind AIServices \
    --sku S0 \
    --custom-domain "$ACCT" \
    --yes -o table
else
  echo "[foundry-project] account exists"
  CUR_LOC=$(az cognitiveservices account show -g "$RG" -n "$ACCT" --query location -o tsv)
  if [[ "${CUR_LOC,,}" == "eastus" ]]; then
    echo "[foundry-project] ERROR: $ACCT is in eastus — Memory stores unsupported there." >&2
    echo "  Re-run with a new account: FOUNDRY_ACCOUNT_SUFFIX=eus2 $0" >&2
    exit 1
  fi
fi

az cognitiveservices account identity assign -g "$RG" -n "$ACCT" >/dev/null

SUB=$(az account show --query id -o tsv)
SCOPE="/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.CognitiveServices/accounts/$ACCT"
OID=$(az ad signed-in-user show --query id -o tsv)

for ROLE in "Azure AI Developer" "Azure AI User" "Cognitive Services OpenAI Contributor"; do
  az role assignment create --assignee-object-id "$OID" --assignee-principal-type User \
    --role "$ROLE" --scope "$SCOPE" >/dev/null 2>&1 || true
done

echo "[foundry-project] ensuring project $PROJECT_NAME…"
az rest --method put \
  --url "https://management.azure.com${SCOPE}/projects/${PROJECT_NAME}?api-version=2025-04-01-preview" \
  --body "{\"location\":\"${LOC}\",\"identity\":{\"type\":\"SystemAssigned\"},\"properties\":{\"description\":\"Agent Context Foundry project\",\"displayName\":\"${PROJECT_NAME}\"}}" \
  >/tmp/foundry-project.json
python3 - <<'PY'
import json
d=json.load(open("/tmp/foundry-project.json"))
print("  project:", d.get("name"), "state:", (d.get("properties") or {}).get("provisioningState"), "loc:", d.get("location"))
PY

# Model deployments on the account (required by memory store definition)
deploy() {
  local name="$1" model="$2" ver="$3" capacity="$4"
  if az cognitiveservices account deployment show -g "$RG" -n "$ACCT" --deployment-name "$name" &>/dev/null; then
    echo "[foundry-project] deployment $name exists"
    return
  fi
  echo "[foundry-project] deploying $name ($model@$ver)…"
  az cognitiveservices account deployment create \
    -g "$RG" -n "$ACCT" \
    --deployment-name "$name" \
    --model-name "$model" \
    --model-version "$ver" \
    --model-format OpenAI \
    --sku-capacity "$capacity" \
    --sku-name "Standard" \
    -o table
}

deploy "$CHAT_DEPLOY" "$CHAT_MODEL" "$CHAT_MODEL_VER" 10
deploy "$EMBED_DEPLOY" "$EMBED_MODEL" "$EMBED_MODEL_VER" 10

PROJECT_EP="https://${ACCT}.services.ai.azure.com/api/projects/${PROJECT_NAME}"
export FOUNDRY_PROJECT_ENDPOINT="$PROJECT_EP"
export FOUNDRY_MEMORY_STORE_NAME="$STORE"
export AZURE_AISERVICES_ACCOUNT="$ACCT"
export AZURE_AISERVICES_ENDPOINT="https://${ACCT}.services.ai.azure.com/"
export FOUNDRY_LOCATION="$LOC"

# Memory needs AccountManagedIdentity → openai.azure.com (not cognitiveservices.azure.com).
# Do NOT attach BYO Agents capabilityHosts with aiServicesConnections for same-account
# deployments — that forces "connected resource" auth and breaks memory item writes.
ACCT_ID=$(az cognitiveservices account show -g "$RG" -n "$ACCT" --query id -o tsv)
OPENAI_EP="https://${ACCT}.openai.azure.com/"
echo "[foundry-project] ensuring AccountManagedIdentity AzureOpenAI connection…"
az rest --method put \
  --url "https://management.azure.com${ACCT_ID}/connections/aoai-account-mi?api-version=2025-04-01-preview" \
  --body "{\"properties\":{\"category\":\"AzureOpenAI\",\"target\":\"${OPENAI_EP}\",\"authType\":\"AccountManagedIdentity\",\"isSharedToAll\":true,\"metadata\":{\"ApiType\":\"Azure\",\"ResourceId\":\"${ACCT_ID}\",\"Location\":\"${LOC}\"}}}" \
  >/tmp/foundry-aoai-conn.json || true

PID=$(az rest --method get \
  --url "https://management.azure.com${SCOPE}/projects/${PROJECT_NAME}?api-version=2025-04-01-preview" \
  --query identity.principalId -o tsv 2>/dev/null || true)
AID=$(az cognitiveservices account show -g "$RG" -n "$ACCT" --query identity.principalId -o tsv)
for PRIN in ${PID:-} "$AID"; do
  [[ -z "$PRIN" ]] && continue
  for ROLE in "Foundry User" "Cognitive Services OpenAI User" "Cognitive Services OpenAI Contributor"; do
    az role assignment create --assignee-object-id "$PRIN" --assignee-principal-type ServicePrincipal \
      --role "$ROLE" --scope "$SCOPE" >/dev/null 2>&1 || true
  done
done

echo "[foundry-project] waiting for RBAC (~25s)…"
sleep 25

bash "$ROOT/azure/scripts/setup-foundry-memory.sh"

# Merge into generated env (preserve Search/KV)
mkdir -p "$GEN_DIR"
if [[ -f "$GEN_DIR/env" ]]; then
  grep -vE '^(export )?(AZURE_AISERVICES_|FOUNDRY_|MEMORY_STORE_)' "$GEN_DIR/env" >"$GEN_DIR/env.tmp" || true
  mv "$GEN_DIR/env.tmp" "$GEN_DIR/env"
else
  : >"$GEN_DIR/env"
fi
{
  echo "export AZURE_AISERVICES_ACCOUNT=$ACCT"
  echo "export AZURE_AISERVICES_ENDPOINT=https://${ACCT}.services.ai.azure.com/"
  echo "export FOUNDRY_PROJECT_ENDPOINT=$PROJECT_EP"
  echo "export FOUNDRY_MEMORY_STORE_NAME=$STORE"
  echo "export FOUNDRY_LOCATION=$LOC"
  echo "export MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME=$CHAT_DEPLOY"
  echo "export MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME=$EMBED_DEPLOY"
} >>"$GEN_DIR/env"

echo "[foundry-project] updated $GEN_DIR/env"
echo "[foundry-project] portal: https://ai.azure.com → pick project in $LOC (account $ACCT)"
echo "[foundry-project] done. Restart app: ./azure/scripts/start.sh"
