#!/usr/bin/env bash
# Start self-hosted Langfuse on the app 57xx port series.
#
#   5776 chat-ui · 5786 sample-apis · 5787 agent-api · 5788 keycloak
#   5789 langfuse-web · 5790 ai-gateway · 5791 minio · 5792 minio-console
#   5793 clickhouse-http · 5794 clickhouse-native · 5795 redis · 5796 postgres
#
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LF_DIR="$ROOT/.run/langfuse"
mkdir -p "$ROOT/.run"

LANGFUSE_WEB_PORT="${LANGFUSE_WEB_PORT:-5789}"
LANGFUSE_AI_GATEWAY_PORT="${LANGFUSE_AI_GATEWAY_PORT:-5790}"
LANGFUSE_MINIO_PORT="${LANGFUSE_MINIO_PORT:-5791}"
LANGFUSE_MINIO_CONSOLE_PORT="${LANGFUSE_MINIO_CONSOLE_PORT:-5792}"
LANGFUSE_CLICKHOUSE_HTTP_PORT="${LANGFUSE_CLICKHOUSE_HTTP_PORT:-5793}"
LANGFUSE_CLICKHOUSE_NATIVE_PORT="${LANGFUSE_CLICKHOUSE_NATIVE_PORT:-5794}"
LANGFUSE_REDIS_PORT="${LANGFUSE_REDIS_PORT:-5795}"
LANGFUSE_POSTGRES_PORT="${LANGFUSE_POSTGRES_PORT:-5796}"
LANGFUSE_WORKER_PORT="${LANGFUSE_WORKER_PORT:-5797}"

if [[ ! -d "$LF_DIR/.git" ]]; then
  echo "[langfuse] cloning official repo (shallow)…"
  rm -rf "$LF_DIR"
  git clone --depth 1 https://github.com/langfuse/langfuse.git "$LF_DIR"
fi

cd "$LF_DIR"
# Reset compose to upstream so port patches are idempotent
git checkout -- docker-compose.yml 2>/dev/null || true

# Stable demo keys so the app .env can reference them without a UI click-through.
export LANGFUSE_INIT_ORG_ID="${LANGFUSE_INIT_ORG_ID:-agent-context-org}"
export LANGFUSE_INIT_ORG_NAME="${LANGFUSE_INIT_ORG_NAME:-Agent Context}"
export LANGFUSE_INIT_PROJECT_ID="${LANGFUSE_INIT_PROJECT_ID:-agent-context}"
export LANGFUSE_INIT_PROJECT_NAME="${LANGFUSE_INIT_PROJECT_NAME:-agent-context}"
export LANGFUSE_INIT_PROJECT_PUBLIC_KEY="${LANGFUSE_INIT_PROJECT_PUBLIC_KEY:-pk-lf-agent-context-local}"
export LANGFUSE_INIT_PROJECT_SECRET_KEY="${LANGFUSE_INIT_PROJECT_SECRET_KEY:-sk-lf-agent-context-local-secret}"
export LANGFUSE_INIT_USER_EMAIL="${LANGFUSE_INIT_USER_EMAIL:-admin@localhost}"
export LANGFUSE_INIT_USER_NAME="${LANGFUSE_INIT_USER_NAME:-Admin}"
export LANGFUSE_INIT_USER_PASSWORD="${LANGFUSE_INIT_USER_PASSWORD:-adminadmin}"
export LANGFUSE_AI_GATEWAY_PORT

if [[ ! -f .env ]]; then
  echo "[langfuse] generating .env secrets…"
  PG=$(openssl rand -hex 16)
  MINIO=$(openssl rand -hex 16)
  cat > .env <<ENV
DATABASE_URL=postgresql://postgres:${PG}@postgres:5432/postgres
POSTGRES_PASSWORD=${PG}
SALT=$(openssl rand -hex 16)
ENCRYPTION_KEY=$(openssl rand -hex 32)
NEXTAUTH_SECRET=$(openssl rand -hex 32)
NEXTAUTH_URL=http://localhost:${LANGFUSE_WEB_PORT}
CLICKHOUSE_PASSWORD=$(openssl rand -hex 16)
REDIS_AUTH=$(openssl rand -hex 16)
MINIO_ROOT_PASSWORD=${MINIO}
LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY=${MINIO}
LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=http://localhost:${LANGFUSE_MINIO_PORT}
LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT=http://localhost:${LANGFUSE_MINIO_PORT}
LANGFUSE_AI_GATEWAY_PORT=${LANGFUSE_AI_GATEWAY_PORT}
LANGFUSE_AI_GATEWAY_PUBLIC_URL=http://localhost:${LANGFUSE_AI_GATEWAY_PORT}
LANGFUSE_INIT_ORG_ID=${LANGFUSE_INIT_ORG_ID}
LANGFUSE_INIT_ORG_NAME=${LANGFUSE_INIT_ORG_NAME}
LANGFUSE_INIT_PROJECT_ID=${LANGFUSE_INIT_PROJECT_ID}
LANGFUSE_INIT_PROJECT_NAME=${LANGFUSE_INIT_PROJECT_NAME}
LANGFUSE_INIT_PROJECT_PUBLIC_KEY=${LANGFUSE_INIT_PROJECT_PUBLIC_KEY}
LANGFUSE_INIT_PROJECT_SECRET_KEY=${LANGFUSE_INIT_PROJECT_SECRET_KEY}
LANGFUSE_INIT_USER_EMAIL=${LANGFUSE_INIT_USER_EMAIL}
LANGFUSE_INIT_USER_NAME=${LANGFUSE_INIT_USER_NAME}
LANGFUSE_INIT_USER_PASSWORD=${LANGFUSE_INIT_USER_PASSWORD}
ENV
else
  for k in LANGFUSE_INIT_ORG_ID LANGFUSE_INIT_ORG_NAME LANGFUSE_INIT_PROJECT_ID \
           LANGFUSE_INIT_PROJECT_NAME LANGFUSE_INIT_PROJECT_PUBLIC_KEY \
           LANGFUSE_INIT_PROJECT_SECRET_KEY LANGFUSE_INIT_USER_EMAIL \
           LANGFUSE_INIT_USER_NAME LANGFUSE_INIT_USER_PASSWORD \
           NEXTAUTH_URL LANGFUSE_AI_GATEWAY_PORT LANGFUSE_AI_GATEWAY_PUBLIC_URL \
           LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT; do
    if ! grep -q "^${k}=" .env 2>/dev/null; then
      case "$k" in
        NEXTAUTH_URL) echo "NEXTAUTH_URL=http://localhost:${LANGFUSE_WEB_PORT}" >> .env ;;
        LANGFUSE_AI_GATEWAY_PORT) echo "LANGFUSE_AI_GATEWAY_PORT=${LANGFUSE_AI_GATEWAY_PORT}" >> .env ;;
        LANGFUSE_AI_GATEWAY_PUBLIC_URL) echo "LANGFUSE_AI_GATEWAY_PUBLIC_URL=http://localhost:${LANGFUSE_AI_GATEWAY_PORT}" >> .env ;;
        LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT) echo "LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=http://localhost:${LANGFUSE_MINIO_PORT}" >> .env ;;
        LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT) echo "LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT=http://localhost:${LANGFUSE_MINIO_PORT}" >> .env ;;
        *) echo "${k}=${!k}" >> .env ;;
      esac
    fi
  done
  # Keep NEXTAUTH_URL / public URLs aligned with 57xx ports
  if grep -q '^NEXTAUTH_URL=' .env; then
    sed -i.bak "s|^NEXTAUTH_URL=.*|NEXTAUTH_URL=http://localhost:${LANGFUSE_WEB_PORT}|" .env
  fi
fi

echo "[langfuse] remapping host ports onto 57xx series…"
WEB_PORT="$LANGFUSE_WEB_PORT" \
GW_PORT="$LANGFUSE_AI_GATEWAY_PORT" \
MINIO_PORT="$LANGFUSE_MINIO_PORT" \
MINIO_CONSOLE_PORT="$LANGFUSE_MINIO_CONSOLE_PORT" \
CH_HTTP="$LANGFUSE_CLICKHOUSE_HTTP_PORT" \
CH_NATIVE="$LANGFUSE_CLICKHOUSE_NATIVE_PORT" \
REDIS_PORT="$LANGFUSE_REDIS_PORT" \
PG_PORT="$LANGFUSE_POSTGRES_PORT" \
WORKER_PORT="$LANGFUSE_WORKER_PORT" \
python3 <<'PY'
import os, re
from pathlib import Path
p = Path("docker-compose.yml")
text = p.read_text()
web = os.environ["WEB_PORT"]
gw = os.environ["GW_PORT"]
minio = os.environ["MINIO_PORT"]
minio_c = os.environ["MINIO_CONSOLE_PORT"]
ch_http = os.environ["CH_HTTP"]
ch_native = os.environ["CH_NATIVE"]
redis = os.environ["REDIS_PORT"]
pg = os.environ["PG_PORT"]

def repl_ports(block: str, mapping: list[tuple[str, str]]) -> str:
    out = block
    for old, new in mapping:
        out = out.replace(old, new)
    return out

# Web UI
text = text.replace("- 3000:3000", f"- {web}:3000")
text = text.replace('"3000:3000"', f'"{web}:3000"')
# AI gateway default host port 3031
text = re.sub(
    r"\$\{LANGFUSE_AI_GATEWAY_PORT:-3031\}:\$\{LANGFUSE_AI_GATEWAY_PORT:-3031\}",
    f"${{LANGFUSE_AI_GATEWAY_PORT:-{gw}}}:${{LANGFUSE_AI_GATEWAY_PORT:-{gw}}}",
    text,
)
# ClickHouse
text = text.replace("127.0.0.1:8123:8123", f"127.0.0.1:{ch_http}:8123")
text = text.replace("127.0.0.1:9000:9000", f"127.0.0.1:{ch_native}:9000")
# MinIO
text = text.replace("- 9090:9000", f"- {minio}:9000")
text = text.replace("127.0.0.1:9091:9001", f"127.0.0.1:{minio_c}:9001")
# Redis / Postgres
text = text.replace("127.0.0.1:6379:6379", f"127.0.0.1:{redis}:6379")
text = text.replace("127.0.0.1:5432:5432", f"127.0.0.1:{pg}:5432")
# Worker telemetry port
text = text.replace("127.0.0.1:3030:3030", f"127.0.0.1:{os.environ['WORKER_PORT']}:3030")
# Default public URLs that still mention 9090 / 3000 / 3031
text = text.replace("http://localhost:9090", f"http://localhost:{minio}")
text = text.replace("http://localhost:3000", f"http://localhost:{web}")
text = text.replace("http://localhost:${LANGFUSE_AI_GATEWAY_PORT:-3031}", f"http://localhost:${{LANGFUSE_AI_GATEWAY_PORT:-{gw}}}")
p.write_text(text)
print(f"web=:{web} gateway=:{gw} minio=:{minio}/{minio_c} ch=:{ch_http}/{ch_native} redis=:{redis} postgres=:{pg}")
PY

echo "[langfuse] docker compose down (clean partial)…"
docker compose down >/dev/null 2>&1 || true

echo "[langfuse] docker compose up -d…"
docker compose up -d

echo "[langfuse] waiting for health on :${LANGFUSE_WEB_PORT}…"
ok=
for i in $(seq 1 72); do
  if curl -sf "http://localhost:${LANGFUSE_WEB_PORT}/api/public/health" >/dev/null 2>&1; then
    ok=1
    break
  fi
  sleep 5
done
if [[ -z "$ok" ]]; then
  echo "[langfuse] not healthy yet — check: docker compose -f $LF_DIR/docker-compose.yml logs langfuse-web" >&2
  docker compose ps >&2 || true
  exit 1
fi

ENV_FILE="$ROOT/.env"
touch "$ENV_FILE"
set_kv() {
  local key="$1" val="$2"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    sed -i.bak "s|^${key}=.*|${key}=${val}|" "$ENV_FILE"
  else
    printf '\n%s=%s\n' "$key" "$val" >> "$ENV_FILE"
  fi
}
set_kv LANGFUSE_HOST "http://localhost:${LANGFUSE_WEB_PORT}"
set_kv LANGFUSE_PUBLIC_KEY "$LANGFUSE_INIT_PROJECT_PUBLIC_KEY"
set_kv LANGFUSE_SECRET_KEY "$LANGFUSE_INIT_PROJECT_SECRET_KEY"

echo "[langfuse] ready → http://localhost:${LANGFUSE_WEB_PORT}"
echo "[langfuse] ports: web ${LANGFUSE_WEB_PORT} · gateway ${LANGFUSE_AI_GATEWAY_PORT} · minio ${LANGFUSE_MINIO_PORT}/${LANGFUSE_MINIO_CONSOLE_PORT} · clickhouse ${LANGFUSE_CLICKHOUSE_HTTP_PORT}/${LANGFUSE_CLICKHOUSE_NATIVE_PORT} · redis ${LANGFUSE_REDIS_PORT} · postgres ${LANGFUSE_POSTGRES_PORT}"
echo "[langfuse] login: ${LANGFUSE_INIT_USER_EMAIL} / ${LANGFUSE_INIT_USER_PASSWORD}"
echo "[langfuse] restart agent to pick up keys: ./azure/scripts/start.sh"
