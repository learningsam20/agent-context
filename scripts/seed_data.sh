#!/usr/bin/env bash
# Idempotent seed: rebuild search index from rich policy/KB corpus.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REINDEX=1
for arg in "$@"; do
  case "$arg" in
    --reindex) REINDEX=1 ;;
    --no-reindex) REINDEX=0 ;;
  esac
done

mkdir -p data/index data/memory data/acl
echo "[seed] ACL: data/acl/acl.yaml"
echo "[seed] Policies + knowledge under data/seed/"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "[seed] Created .env from .env.example"
fi

rebuild() {
  local venv="$ROOT/.venv"
  if [[ ! -d "$venv" ]]; then
    python3 -m venv "$venv"
  fi
  # shellcheck disable=SC1091
  source "$venv/bin/activate"
  pip install -q --upgrade pip
  pip install -q -e "$ROOT/apps/shared"
  export PYTHONPATH="$ROOT/apps/shared${PYTHONPATH:+:$PYTHONPATH}"
  python <<'PY'
from agent_context.settings import get_settings
from agent_context.index import build_index
s = get_settings()
chunks = build_index(s, redact_ingest=s.pii_redact_ingest)
print(f"[seed] indexed {len(chunks)} chunks -> {s.index_dir}/chunks.json")
PY
}

if [[ "$REINDEX" == "1" ]]; then
  rebuild
fi

cat <<'EOF'
[seed] Access variance (see data/acl/acl.yaml):
  Engineer  -> eng runbooks, private notes, shared FAQ, dual-grant, eng policies
  Manager   -> finance (intersection), HR, shared FAQ, dual-grant (user), mgr policies
  engineer-001 only -> kb-eng-private-notes
  manager-001 + Manager -> kb-mgr-finance
EOF

echo "[seed] done"
