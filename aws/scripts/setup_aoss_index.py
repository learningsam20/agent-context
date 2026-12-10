#!/usr/bin/env python3
"""Create AOSS index + ingest seed with OpenRouter embeds (interim vs Bedrock KB).

Bedrock Knowledge Bases are blocked when account Titan/Cohere embed RPM quota is 0.
This path indexes into OpenSearch Serverless directly using OpenRouter free embeddings
when available; otherwise documents are stored for BM25 ACL-filtered search.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "shared"))

from agent_context.embed_presets import EmbedPresetsError, vectors_for_chunks  # noqa: E402
from agent_context.index import build_index  # noqa: E402
from agent_context.settings import get_settings  # noqa: E402

GEN = ROOT / "aws" / ".generated" / "env"
VECTOR_FIELD = "embedding"


def _index_name(dim: int) -> str:
    # Include dim so AOSS mapping changes don't collide with stale indexes
    base = os.environ.get("AWS_AOSS_INDEX_NAME", "agent-context-chunks")
    if base.endswith(f"-{dim}"):
        return base
    # strip prior -NNN suffix
    parts = base.rsplit("-", 1)
    if len(parts) == 2 and parts[1].isdigit():
        base = parts[0]
    return f"{base}-{dim}"


def _load_dotenv() -> None:
    for p in (ROOT / ".env", GEN):
        if not p.is_file():
            continue
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :]
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _upsert_gen(**kwargs: str) -> None:
    GEN.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, str] = {}
    if GEN.is_file():
        for line in GEN.read_text().splitlines():
            if line.startswith("export ") and "=" in line:
                k, v = line[len("export ") :].split("=", 1)
                existing[k] = v
    existing.update(kwargs)
    GEN.write_text("".join(f"export {k}={v}\n" for k, v in existing.items()))


def _client(endpoint: str, region: str):
    import boto3
    from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection

    host = urlparse(endpoint).hostname or endpoint.replace("https://", "").split("/")[0]
    session = boto3.Session(region_name=region)
    creds = session.get_credentials()
    if creds is None:
        raise RuntimeError("No AWS credentials")
    auth = AWSV4SignerAuth(creds, region, "aoss")
    return OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=120,
    )


def _ensure_index(client, index_name: str, dim: int) -> None:
    if client.indices.exists(index=index_name):
        print(f"[aoss-index] index {index_name} exists")
        return
    body = {
        "settings": {
            "index": {
                "knn": True,
                "knn.algo_param.ef_search": 512,
                "number_of_shards": 1,
            }
        },
        "mappings": {
            "properties": {
                VECTOR_FIELD: {
                    "type": "knn_vector",
                    "dimension": dim,
                    "method": {
                        "name": "hnsw",
                        "engine": "faiss",
                        "space_type": "l2",
                        "parameters": {"ef_construction": 512, "m": 16},
                    },
                },
                "chunk_id": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
                "source_id": {"type": "text"},
                "title": {"type": "text"},
                "uri": {"type": "text"},
                "text": {"type": "text"},
                "kind": {"type": "keyword"},
                "kb_or_policy_id": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
            }
        },
    }
    last = ""
    for attempt in range(12):
        try:
            client.indices.create(index=index_name, body=body)
            print(f"[aoss-index] created {index_name} dim={dim}")
            time.sleep(8)  # AOSS mapping propagation
            return
        except Exception as e:
            msg = str(e)
            if "resource_already_exists" in msg or "already_exists" in msg.lower():
                print(f"[aoss-index] index {index_name} already exists")
                return
            last = msg
            print(f"[aoss-index] create attempt {attempt + 1}/12 → {last[:300]}")
            time.sleep(8)
    raise RuntimeError(f"Failed to create AOSS index: {last}")


def main() -> int:
    _load_dotenv()
    settings = get_settings()
    region = os.environ.get("AWS_REGION") or settings.aws_region or "us-east-1"
    endpoint = (os.environ.get("AWS_AOSS_COLLECTION_ENDPOINT") or "").strip().rstrip("/")
    if not endpoint:
        print("[aoss-index] AWS_AOSS_COLLECTION_ENDPOINT required", file=sys.stderr)
        return 1
    if not endpoint.startswith("http"):
        endpoint = f"https://{endpoint}"

    print("[aoss-index] building seed chunks…")
    rows = build_index(settings, redact_ingest=True)
    print(f"[aoss-index] {len(rows)} chunks; resolving embeddings (presets / OpenRouter)…")

    try:
        all_vectors, source = vectors_for_chunks(settings, rows, allow_live=True)
    except EmbedPresetsError as e:
        print(f"[aoss-index] {e}", file=sys.stderr)
        print(
            "[aoss-index] Generate presets first: "
            "apps/agent-api/.venv/bin/python aws/scripts/generate_embed_presets.py",
            file=sys.stderr,
        )
        return 1

    dim = len(all_vectors[0])
    index_name = _index_name(dim)
    os.environ["AWS_AOSS_EMBED_DIM"] = str(dim)
    os.environ["AWS_AOSS_INDEX_NAME"] = index_name
    print(f"[aoss-index] vectors from {source} dim={dim} index={index_name}")

    client = _client(endpoint, region)
    _ensure_index(client, index_name, dim)

    # Clear prior docs (AOSS auto-ids → delete_by_query to avoid duplicates on re-run)
    try:
        client.delete_by_query(
            index=index_name,
            body={"query": {"match_all": {}}},
            conflicts="proceed",
        )
        print("[aoss-index] cleared existing docs in index")
        time.sleep(3)
    except Exception as e:
        print(f"[aoss-index] clear note: {e}")

    indexed = 0
    batch_size = 8
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        vectors = all_vectors[i : i + batch_size]

        docs: list[dict] = []
        for j, row in enumerate(batch):
            assert len(vectors[j]) == dim, f"dim mismatch for {row['chunk_id']}"
            docs.append(
                {
                    "chunk_id": row["chunk_id"],
                    "source_id": row["source_id"],
                    "title": row["title"],
                    "uri": row["uri"],
                    "text": row["text"],
                    "kind": row["kind"],
                    "kb_or_policy_id": row["kb_or_policy_id"],
                    VECTOR_FIELD: vectors[j],
                }
            )

        # AOSS does not support custom document _id on index/create
        from opensearchpy import helpers

        try:
            ok, errors = helpers.bulk(
                client,
                (
                    {"_op_type": "index", "_index": index_name, "_source": d}
                    for d in docs
                ),
                raise_on_error=False,
            )
            indexed += int(ok or 0)
            if errors:
                print(f"[aoss-index] bulk warnings: {str(errors)[:400]}")
                return 1
        except Exception as e:
            print(f"[aoss-index] bulk failed ({e}); falling back to single index")
            for doc in docs:
                client.index(index=index_name, body=doc)
                indexed += 1

        print(f"  indexed through {min(i + batch_size, len(rows))}/{len(rows)}")
        time.sleep(0.4)

    # AOSS is eventually consistent
    time.sleep(8)
    try:
        count = client.count(index=index_name).get("count", 0)
    except Exception:
        count = "?"

    _upsert_gen(
        AWS_AOSS_COLLECTION_ENDPOINT=endpoint,
        AWS_AOSS_INDEX_NAME=index_name,
        AWS_AOSS_EMBED_DIM=str(dim),
        AWS_KNOWLEDGE_BACKEND="aoss-openrouter",
    )
    print(
        f"[aoss-index] ok index={index_name} bulk_ok≈{indexed} "
        f"embedded={len(rows)}/{len(rows)} via={source} count≈{count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
