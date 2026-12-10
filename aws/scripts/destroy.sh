#!/usr/bin/env bash
# Destroy AWS Terraform stack (S3, AOSS, Secrets, IAM). AgentCore Memory / Bedrock KB
# / AOSS indexes created by setup scripts are deleted best-effort via AWS APIs.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TF_DIR="$ROOT/aws/terraform"
GEN="$ROOT/aws/.generated/env"

if [[ -f "$ROOT/.env" ]]; then
  # shellcheck disable=SC1091
  set -a && source "$ROOT/.env" && set +a
fi
# shellcheck disable=SC1090
[[ -f "$GEN" ]] && set -a && source "$GEN" && set +a

REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"

# aws login sessions need env-exported keys for Terraform / some SDKs
if [[ -n "${AWS_PROFILE:-}" ]]; then
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_CREDENTIAL_EXPIRATION || true
  eval "$(aws configure export-credentials --profile "$AWS_PROFILE" --format env)"
fi

if [[ -n "${AWS_BEDROCK_KB_ID:-}" ]]; then
  echo "[destroy] deleting Bedrock KB ${AWS_BEDROCK_KB_ID} (best-effort)…"
  if [[ -n "${AWS_BEDROCK_DS_ID:-}" ]]; then
    aws bedrock-agent delete-data-source \
      --knowledge-base-id "$AWS_BEDROCK_KB_ID" \
      --data-source-id "$AWS_BEDROCK_DS_ID" 2>/dev/null || true
    sleep 5
  fi
  aws bedrock-agent delete-knowledge-base --knowledge-base-id "$AWS_BEDROCK_KB_ID" 2>/dev/null || true
fi

if [[ -n "${AWS_AGENTCORE_MEMORY_ID:-}" ]]; then
  echo "[destroy] deleting AgentCore Memory ${AWS_AGENTCORE_MEMORY_ID} (best-effort)…"
  aws bedrock-agentcore-control delete-memory --memory-id "$AWS_AGENTCORE_MEMORY_ID" 2>/dev/null \
    || aws bedrock-agentcore-control delete-memory --memoryId "$AWS_AGENTCORE_MEMORY_ID" 2>/dev/null \
    || true
fi

# Optional helper IAM user from AOSS bootstrap
aws iam delete-user-policy --user-name agentctx-aoss-admin --policy-name aoss-api 2>/dev/null || true
for k in $(aws iam list-access-keys --user-name agentctx-aoss-admin --query 'AccessKeyMetadata[].AccessKeyId' --output text 2>/dev/null || true); do
  aws iam delete-access-key --user-name agentctx-aoss-admin --access-key-id "$k" 2>/dev/null || true
done
aws iam delete-user --user-name agentctx-aoss-admin 2>/dev/null || true

if [[ -d "$TF_DIR" ]]; then
  echo "[destroy] terraform destroy in $TF_DIR"
  cd "$TF_DIR"
  if [[ -f terraform.tfstate ]] || [[ -d .terraform ]]; then
    terraform init -input=false >/dev/null
    terraform destroy -auto-approve -input=false || true
  fi
fi

rm -rf "$ROOT/aws/.generated"
# restore local .env cloud target away from aws if present
if [[ -f "$ROOT/.env" ]] && grep -q '^CLOUD_TARGET=aws' "$ROOT/.env"; then
  sed -i.bak 's/^CLOUD_TARGET=aws/CLOUD_TARGET=local/' "$ROOT/.env" && rm -f "$ROOT/.env.bak"
fi
bash "$ROOT/common/scripts/teardown.sh" || true
echo "[destroy] done"
