"""Foundry IQ (Azure AI Search knowledge bases) retrieve client."""

from __future__ import annotations

import json
from typing import Any

import httpx

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.index import Chunk
from agent_context.settings import Settings


class FoundryIQError(RuntimeError):
    pass


def _allowed_ids(settings: Settings, principal: Principal) -> list[str]:
    acl = load_acl(settings.acl_path)
    return sorted(
        {e["id"] for e in accessible_policies(acl, principal)}
        | {e["id"] for e in accessible_kbs(acl, principal)}
    )


def _chunk_from_fields(
    *,
    chunk_id: str,
    source_id: str,
    title: str,
    uri: str,
    text: str,
    kind: str,
    kb_or_policy_id: str,
    score: float,
) -> Chunk | None:
    text = (text or "").strip()
    if not text or text in ("[]", "{}", "null"):
        return None
    return Chunk(
        chunk_id=chunk_id,
        source_id=source_id,
        title=title or "source",
        uri=uri or "",
        text=text,
        kind=kind or "knowledge",
        kb_or_policy_id=kb_or_policy_id or "",
        score=score,
    )


def _chunks_from_references(payload: dict[str, Any]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for ref in payload.get("references") or []:
        src = ref.get("sourceData") or ref.get("source_data") or {}
        text = src.get("text") or ref.get("content") or ref.get("excerpt") or ""
        title = src.get("title") or ref.get("title") or ref.get("id") or "source"
        c = _chunk_from_fields(
            chunk_id=str(ref.get("id") or src.get("id") or src.get("chunk_id") or title),
            source_id=str(src.get("source_id") or ref.get("docKey") or ref.get("id") or ""),
            title=str(title),
            uri=str(src.get("uri") or ""),
            text=str(text),
            kind=str(src.get("kind") or "knowledge"),
            kb_or_policy_id=str(src.get("kb_or_policy_id") or ""),
            score=float(ref.get("rerankerScore") or ref.get("score") or 0),
        )
        if c:
            chunks.append(c)
    return chunks


def _extract_text_parts(content: Any) -> list[str]:
    """Normalize Foundry response content blocks to plain text strings."""
    if content is None:
        return []
    if isinstance(content, str):
        return [content]
    if isinstance(content, dict):
        if content.get("type") == "text" and "text" in content:
            return [str(content["text"])]
        if "content" in content:
            return _extract_text_parts(content["content"])
        return []
    if isinstance(content, list):
        out: list[str] = []
        for item in content:
            out.extend(_extract_text_parts(item))
        return out
    return [str(content)]


def _chunks_from_response(payload: dict[str, Any]) -> list[Chunk]:
    """Parse extractiveData response blocks; skip empty [] payloads."""
    chunks: list[Chunk] = []
    response = payload.get("response")
    if not isinstance(response, list):
        return chunks
    for i, item in enumerate(response):
        parts = _extract_text_parts(item.get("content") if isinstance(item, dict) else item)
        for j, part in enumerate(parts):
            part = part.strip()
            if not part or part in ("[]", "{}", "null"):
                continue
            # Often a JSON array of {ref_id, title, content, terms}
            if part.startswith("["):
                try:
                    arr = json.loads(part)
                except json.JSONDecodeError:
                    arr = None
                if isinstance(arr, list):
                    if not arr:
                        continue
                    for k, row in enumerate(arr):
                        if not isinstance(row, dict):
                            continue
                        c = _chunk_from_fields(
                            chunk_id=str(row.get("ref_id", f"resp-{i}-{j}-{k}")),
                            source_id=str(row.get("terms") or row.get("ref_id") or ""),
                            title=str(row.get("title") or "Foundry IQ extract"),
                            uri="",
                            text=str(row.get("content") or ""),
                            kind="knowledge",
                            kb_or_policy_id=str(row.get("terms") or ""),
                            score=1.0,
                        )
                        if c:
                            chunks.append(c)
                    continue
            c = _chunk_from_fields(
                chunk_id=f"resp-{i}-{j}",
                source_id=f"resp-{i}",
                title="Foundry IQ extract",
                uri="",
                text=part,
                kind="knowledge",
                kb_or_policy_id="",
                score=1.0,
            )
            if c:
                chunks.append(c)
    return chunks


def _keyword_fallback(
    settings: Settings,
    *,
    endpoint: str,
    api_key: str,
    query: str,
    allowed: list[str],
    top_k: int,
) -> list[Chunk]:
    """Azure AI Search keyword/semantic docs API — same index, still cloud-only."""
    index = settings.azure_search_index or "agent-context-chunks"
    allowed_csv = ",".join(allowed)
    filter_expr = f"search.in(kb_or_policy_id, '{allowed_csv}', ',')"
    url = f"{endpoint}/indexes/{index}/docs/search?api-version=2026-10-01"
    # Prefer semantic when available; fall back to simple if rejected.
    bodies = [
        {
            "search": query,
            "top": top_k,
            "filter": filter_expr,
            "queryType": "semantic",
            "semanticConfiguration": "default",
            "select": "id,source_id,title,uri,text,kind,kb_or_policy_id",
        },
        {
            "search": query,
            "top": top_k,
            "filter": filter_expr,
            "select": "id,source_id,title,uri,text,kind,kb_or_policy_id",
        },
    ]
    headers = {"Content-Type": "application/json", "api-key": api_key}
    with httpx.Client(timeout=60.0) as client:
        for body in bodies:
            resp = client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                continue
            payload = resp.json()
            chunks: list[Chunk] = []
            for doc in payload.get("value") or []:
                c = _chunk_from_fields(
                    chunk_id=str(doc.get("id") or doc.get("source_id") or ""),
                    source_id=str(doc.get("source_id") or doc.get("id") or ""),
                    title=str(doc.get("title") or "source"),
                    uri=str(doc.get("uri") or ""),
                    text=str(doc.get("text") or ""),
                    kind=str(doc.get("kind") or "knowledge"),
                    kb_or_policy_id=str(doc.get("kb_or_policy_id") or ""),
                    score=float(doc.get("@search.rerankerScore") or doc.get("@search.score") or 0),
                )
                if c:
                    chunks.append(c)
            if chunks:
                return chunks[:top_k]
    return []


def retrieve(
    settings: Settings,
    principal: Principal,
    query: str,
    *,
    top_k: int = 6,
) -> list[Chunk]:
    endpoint = (settings.azure_search_endpoint or "").rstrip("/")
    api_key = settings.azure_search_api_key or ""
    kb = settings.azure_foundry_iq_kb or "agent-context-kb"
    ks = settings.azure_foundry_iq_ks or "agent-context-ks"
    if not endpoint or not api_key:
        raise FoundryIQError("AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_API_KEY required for Foundry IQ")

    allowed = _allowed_ids(settings, principal)
    if not allowed:
        return []

    allowed_csv = ",".join(allowed)
    filter_expr = f"search.in(kb_or_policy_id, '{allowed_csv}', ',')"
    url = f"{endpoint}/knowledgebases('{kb}')/retrieve?api-version=2026-10-01"
    body: dict[str, Any] = {
        "intents": [{"type": "semantic", "search": query}],
        "retrievalReasoningEffort": {"kind": "minimal"},
        "outputMode": "extractiveData",
        "includeActivity": False,
        "maxOutputDocuments": top_k,
        "knowledgeSourceParams": [
            {
                "knowledgeSourceName": ks,
                "kind": "searchIndex",
                "alwaysQuerySource": True,
                "failOnError": True,
                "includeReferences": True,
                "includeReferenceSourceData": True,
                "maxOutputDocuments": max(top_k, 50),
                "filterAddOn": filter_expr,
            }
        ],
    }
    headers = {"Content-Type": "application/json", "api-key": api_key}
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            raise FoundryIQError(f"Foundry IQ retrieve failed: {resp.status_code} {resp.text[:500]}")
        payload = resp.json()

    if payload.get("error"):
        raise FoundryIQError(str(payload["error"]))

    chunks = _chunks_from_references(payload)
    if not chunks:
        chunks = _chunks_from_response(payload)
    if not chunks:
        # Foundry extractive sometimes returns empty for short/vague queries; keyword on same index.
        chunks = _keyword_fallback(
            settings,
            endpoint=endpoint,
            api_key=api_key,
            query=query,
            allowed=allowed,
            top_k=top_k,
        )
    return chunks[:top_k]
