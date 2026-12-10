from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.pii import redact
from agent_context.settings import Settings


@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    title: str
    uri: str
    text: str
    kind: str  # policy | knowledge
    kb_or_policy_id: str
    score: float = 0.0


_TOKEN = re.compile(r"[a-z0-9_]+", re.I)


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def _chunk_markdown(text: str, max_chars: int = 900) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    size = 0
    for line in text.splitlines(keepends=True):
        if size + len(line) > max_chars and buf:
            parts.append("".join(buf).strip())
            buf, size = [], 0
        buf.append(line)
        size += len(line)
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def build_index(settings: Settings, redact_ingest: bool = True) -> list[dict[str, Any]]:
    acl = load_acl(settings.acl_path)
    seed = settings.seed_dir
    chunks: list[dict[str, Any]] = []

    for pol in acl.get("policy_docs", []):
        path = seed / pol["path"]
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8")
        if redact_ingest:
            raw = redact(raw)
        for i, piece in enumerate(_chunk_markdown(raw)):
            chunks.append(
                {
                    "chunk_id": f"{pol['id']}::{i}",
                    "source_id": pol["id"],
                    "title": pol.get("title") or pol["id"],
                    "uri": str(path),
                    "text": piece,
                    "kind": "policy",
                    "kb_or_policy_id": pol["id"],
                    "allowed_roles": pol.get("allowed_roles") or [],
                    "allowed_user_ids": [],
                    "grant_mode": "union",
                    "entry": pol,
                }
            )

    for kb in acl.get("knowledge_bases", []):
        folder = seed / kb["path"]
        if not folder.exists():
            continue
        for path in sorted(folder.rglob("*.md")):
            raw = path.read_text(encoding="utf-8")
            if redact_ingest:
                raw = redact(raw)
            rel = path.relative_to(seed)
            for i, piece in enumerate(_chunk_markdown(raw)):
                chunks.append(
                    {
                        "chunk_id": f"{kb['id']}::{path.stem}::{i}",
                        "source_id": f"{kb['id']}/{path.name}",
                        "title": f"{kb.get('title')} — {path.stem}",
                        "uri": str(rel),
                        "text": piece,
                        "kind": "knowledge",
                        "kb_or_policy_id": kb["id"],
                        "allowed_roles": kb.get("allowed_roles") or [],
                        "allowed_user_ids": kb.get("allowed_user_ids") or [],
                        "grant_mode": kb.get("grant_mode") or "union",
                        "entry": kb,
                    }
                )

    settings.index_dir.mkdir(parents=True, exist_ok=True)
    out = settings.index_dir / "chunks.json"
    # strip non-serializable entry duplication lightly
    serializable = []
    for c in chunks:
        row = {k: v for k, v in c.items() if k != "entry"}
        row["acl_ref"] = c["kb_or_policy_id"]
        serializable.append(row)
    out.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    meta = {
        "chunk_count": len(serializable),
        "policies": len(acl.get("policy_docs", [])),
        "knowledge_bases": len(acl.get("knowledge_bases", [])),
    }
    (settings.index_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return serializable


def load_chunks(settings: Settings) -> list[dict[str, Any]]:
    path = settings.index_dir / "chunks.json"
    if not path.exists():
        return build_index(settings)
    return json.loads(path.read_text(encoding="utf-8"))


def _allowed_ids(acl: dict[str, Any], principal: Principal) -> set[str]:
    ids = {e["id"] for e in accessible_policies(acl, principal)}
    ids |= {e["id"] for e in accessible_kbs(acl, principal)}
    return ids


# Drop common query glue so ACL-sensitive lookups need real content overlap.
_STOP = {
    "a", "an", "the", "is", "are", "was", "were", "what", "which", "who", "how",
    "do", "i", "me", "my", "we", "our", "you", "your", "to", "of", "in", "on",
    "for", "and", "or", "with", "about", "from", "at", "by", "be", "can", "does",
}


def search(
    settings: Settings,
    principal: Principal,
    query: str,
    top_k: int = 6,
    min_score: float = 0.34,
    min_overlap: int = 2,
) -> list[Chunk]:
    acl = load_acl(settings.acl_path)
    allowed = _allowed_ids(acl, principal)
    q = {t for t in _tokenize(query) if t not in _STOP and len(t) > 2}
    if not q:
        return []
    hits: list[Chunk] = []
    for row in load_chunks(settings):
        if row["kb_or_policy_id"] not in allowed:
            continue
        tokens = _tokenize(row["text"] + " " + row["title"])
        overlap = len(q & tokens)
        if overlap < min_overlap:
            continue
        score = overlap / max(len(q), 1)
        if score < min_score:
            continue
        hits.append(
            Chunk(
                chunk_id=row["chunk_id"],
                source_id=row["source_id"],
                title=row["title"],
                uri=row["uri"],
                text=row["text"],
                kind=row["kind"],
                kb_or_policy_id=row["kb_or_policy_id"],
                score=round(score, 4),
            )
        )
    hits.sort(key=lambda c: c.score, reverse=True)
    return hits[:top_k]


def citations(chunks: list[Chunk]) -> list[dict[str, Any]]:
    return [
        {
            "source_id": c.source_id,
            "title": c.title,
            "uri": c.uri,
            "snippet": c.text[:280],
            "score": c.score,
        }
        for c in chunks
    ]
