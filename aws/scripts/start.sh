#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GEN="$ROOT/aws/.generated/env"

# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a

export CLOUD_TARGET=aws
export AWS_REQUIRE_CLOUD_SERVICES="${AWS_REQUIRE_CLOUD_SERVICES:-true}"

if [[ -f "$GEN" ]]; then
  echo "[aws] loading provisioned env from aws/.generated/env"
  # shellcheck disable=SC1090
  set -a && source "$GEN" && set +a
  export CLOUD_TARGET=aws
else
  echo "[aws] ERROR: aws/.generated/env missing — run ./aws/scripts/provision.sh first" >&2
  echo "[aws]       (Secrets Manager + AgentCore Memory + Bedrock Knowledge Base)" >&2
  exit 1
fi

export AWS_REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-$AWS_REGION}"

if [[ -z "${AWS_AGENTCORE_MEMORY_ID:-}" ]]; then
  echo "[aws] WARN: AWS_AGENTCORE_MEMORY_ID unset — run ./aws/scripts/setup-agentcore-memory.sh" >&2
fi
export AWS_KNOWLEDGE_BACKEND="${AWS_KNOWLEDGE_BACKEND:-aoss-openrouter}"
if [[ -z "${AWS_AOSS_COLLECTION_ENDPOINT:-}" ]]; then
  echo "[aws] WARN: AWS_AOSS_COLLECTION_ENDPOINT unset — run ./aws/scripts/provision.sh" >&2
fi
if [[ "$AWS_KNOWLEDGE_BACKEND" == "bedrock-kb" && -z "${AWS_BEDROCK_KB_ID:-}" ]]; then
  echo "[aws] WARN: AWS_BEDROCK_KB_ID unset — run ./aws/scripts/setup-bedrock-kb.sh" >&2
fi

echo "[aws] CLOUD_TARGET=aws UI :${CHAT_UI_PORT:-5776} agent :${AGENT_API_PORT:-5787}"
echo "[aws] region=${AWS_REGION} secrets_prefix=${AWS_SECRETS_PREFIX:-unset}"
echo "[aws] AgentCore memory=${AWS_AGENTCORE_MEMORY_ID:-unset}"
echo "[aws] knowledge=${AWS_KNOWLEDGE_BACKEND} aoss=${AWS_AOSS_INDEX_NAME:-agent-context-chunks}"
echo "[aws] bucket=${AWS_S3_KNOWLEDGE_BUCKET:-unset} bedrock_kb=${AWS_BEDROCK_KB_ID:-unset}"

echo "[aws] restarting agent-api with AgentCore env…"
bash "$ROOT/common/scripts/kill.sh" agent-api >/dev/null 2>&1 || true
exec "$ROOT/common/scripts/start.sh" "$@"
