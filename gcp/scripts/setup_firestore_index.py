#!/usr/bin/env python3
"""Create Firestore collection + ingest seed with embed presets (interim vs Vertex VS)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "shared"))

from agent_context.embed_presets import EmbedPresetsError, vectors_for_chunks  # noqa: E402
from agent_context.index import build_index  # noqa: E402
from agent_context.settings import get_settings  # noqa: E402

GEN = ROOT / "gcp" / ".generated" / "env"
VECTOR_FIELD = "embedding"
COLLECTION_DEFAULT = "agent_context_chunks"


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


def main() -> int:
    _load_dotenv()
    project = os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT") or ""
    database = os.environ.get("GCP_FIRESTORE_DATABASE") or "(default)"
    collection = os.environ.get("GCP_FIRESTORE_COLLECTION") or COLLECTION_DEFAULT
    if not project:
        print("[firestore-index] GCP_PROJECT required", file=sys.stderr)
        return 1

    from google.cloud import firestore
    from google.cloud.firestore_v1.vector import Vector

    settings = get_settings()
    rows = build_index(settings, redact_ingest=True)
    print(f"[firestore-index] {len(rows)} chunks; resolving embeddings (presets / OpenRouter)…")
    try:
        vectors, source = vectors_for_chunks(settings, rows, allow_live=True)
    except EmbedPresetsError as e:
        print(f"[firestore-index] {e}", file=sys.stderr)
        return 1
    dim = len(vectors[0])
    print(f"[firestore-index] vectors from {source} dim={dim}")

    client = firestore.Client(project=project, database=database)
    col = client.collection(collection)
    batch = client.batch()
    pending = 0
    written = 0
    for row, vec in zip(rows, vectors):
        doc_id = str(row["chunk_id"]).replace("/", "_")[:700]
        ref = col.document(doc_id)
        batch.set(
            ref,
            {
                "chunk_id": row["chunk_id"],
                "source_id": row.get("source_id") or "",
                "title": row.get("title") or "",
                "uri": row.get("uri") or "",
                "text": row.get("text") or "",
                "kind": row.get("kind") or "knowledge",
                "kb_or_policy_id": row.get("kb_or_policy_id") or "",
                VECTOR_FIELD: Vector(list(vec)),
                "embed_dim": dim,
            },
        )
        pending += 1
        written += 1
        if pending >= 400:
            batch.commit()
            batch = client.batch()
            pending = 0
    if pending:
        batch.commit()

    print(f"[firestore-index] wrote {written} docs dim={dim} collection={collection}")
    _upsert_gen(
        GCP_FIRESTORE_COLLECTION=collection,
        GCP_FIRESTORE_DATABASE=database,
        GCP_FIRESTORE_EMBED_DIM=str(dim),
        GCP_KNOWLEDGE_BACKEND="firestore-openrouter",
    )

    bucket = os.environ.get("GCP_GCS_KNOWLEDGE_BUCKET") or ""
    if bucket:
        try:
            from google.cloud import storage

            gcs = storage.Client(project=project)
            b = gcs.bucket(bucket)
            for row in rows:
                path = f"seed/{row.get('kb_or_policy_id')}/{row['chunk_id']}.txt"
                b.blob(path).upload_from_string(row.get("text") or "", content_type="text/plain")
            print(f"[firestore-index] mirrored seed texts to gs://{bucket}/seed/")
        except Exception as e:  # noqa: BLE001
            print(f"[firestore-index] GCS mirror skipped: {e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
