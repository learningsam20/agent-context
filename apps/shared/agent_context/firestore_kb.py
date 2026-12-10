"""Firestore vector knowledge retrieve — interim Foundry IQ / Vertex Vector Search stand-in.

Indexes seed chunks into Firestore with embed presets (same vectors as AWS AOSS path).
Vertex AI Vector Search remains the long-term Foundry IQ analogue when index endpoints exist.
"""

from __future__ import annotations

import math
import os
from typing import Any

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.embed_presets import EmbedPresetsError, embed_query_preset
from agent_context.index import Chunk
from agent_context.openrouter_embed import OpenRouterEmbedError
from agent_context.settings import Settings

COLLECTION_DEFAULT = "agent_context_chunks"
VECTOR_FIELD = "embedding"


class FirestoreKBError(RuntimeError):
    pass


def _allowed_ids(settings: Settings, principal: Principal) -> set[str]:
    acl = load_acl(settings.acl_path)
    return {
        e["id"]
        for e in (accessible_policies(acl, principal) + accessible_kbs(acl, principal))
    }


def _project(settings: Settings) -> str:
    p = (settings.gcp_project or os.environ.get("GCP_PROJECT") or "").strip()
    if not p:
        raise FirestoreKBError("GCP_PROJECT required")
    return p


def _collection(settings: Settings) -> str:
    return (
        settings.gcp_firestore_collection
        or os.environ.get("GCP_FIRESTORE_COLLECTION")
        or COLLECTION_DEFAULT
    ).strip()


def _client(settings: Settings):
    try:
        from google.cloud import firestore
    except ImportError as e:
        raise FirestoreKBError("google-cloud-firestore required") from e
    database = (
        settings.gcp_firestore_database
        or os.environ.get("GCP_FIRESTORE_DATABASE")
        or "(default)"
    )
    return firestore.Client(project=_project(settings), database=database)


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _doc_to_chunk(doc_id: str, data: dict[str, Any], score: float) -> Chunk | None:
    text = (data.get("text") or "").strip()
    if not text:
        return None
    kb_id = str(data.get("kb_or_policy_id") or "")
    if not kb_id:
        return None
    return Chunk(
        chunk_id=str(data.get("chunk_id") or doc_id or kb_id),
        source_id=str(data.get("source_id") or data.get("uri") or kb_id),
        title=str(data.get("title") or kb_id),
        uri=str(data.get("uri") or ""),
        text=text,
        kind="policy" if kb_id.startswith("pol-") else "knowledge",
        kb_or_policy_id=kb_id,
        score=float(score),
    )


def retrieve(settings: Settings, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
    allowed = _allowed_ids(settings, principal)
    if not allowed:
        return []

    client = _client(settings)
    col = _collection(settings)
    # Pull ACL-filtered candidates (seed corpus is small); prefer vector find_nearest when available.
    vector: list[float] | None = None
    try:
        vector = embed_query_preset(settings, query)
    except (OpenRouterEmbedError, EmbedPresetsError):
        vector = None

    chunks: list[Chunk] = []
    if vector is not None:
        try:
            from google.cloud.firestore_v1.vector import Vector
            from google.cloud.firestore_v1.base_vector_query import DistanceMeasure

            q = (
                client.collection(col)
                .where("kb_or_policy_id", "in", list(allowed)[:30])
                .find_nearest(
                    vector_field=VECTOR_FIELD,
                    query_vector=Vector(vector),
                    distance_measure=DistanceMeasure.COSINE,
                    limit=max(top_k * 2, 12),
                )
            )
            for snap in q.stream():
                data = snap.to_dict() or {}
                emb = data.get(VECTOR_FIELD)
                if hasattr(emb, "value"):
                    emb = list(emb.value)
                score = _cosine(vector, list(emb or []))
                ch = _doc_to_chunk(snap.id, data, score)
                if ch and ch.kb_or_policy_id in allowed:
                    chunks.append(ch)
            if chunks:
                chunks.sort(key=lambda c: c.score, reverse=True)
                return chunks[:top_k]
        except Exception:
            # fall through to client-side cosine / lexical
            pass

    # Client-side scan (small seed) with cosine or lexical fallback
    docs: list[tuple[str, dict[str, Any]]] = []
    try:
        for snap in client.collection(col).stream():
            data = snap.to_dict() or {}
            if str(data.get("kb_or_policy_id") or "") not in allowed:
                continue
            docs.append((snap.id, data))
    except Exception as e:
        raise FirestoreKBError(f"Firestore stream failed: {e}") from e

    scored: list[tuple[float, Chunk]] = []
    qlow = query.lower()
    for doc_id, data in docs:
        emb = data.get(VECTOR_FIELD)
        if hasattr(emb, "value"):
            emb = list(emb.value)
        if vector is not None and emb:
            score = _cosine(vector, list(emb))
        else:
            text = f"{data.get('title', '')} {data.get('text', '')}".lower()
            score = 1.0 if qlow and qlow in text else (0.2 if any(t in text for t in qlow.split()) else 0.0)
        ch = _doc_to_chunk(doc_id, data, score)
        if ch:
            scored.append((score, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:top_k]]
