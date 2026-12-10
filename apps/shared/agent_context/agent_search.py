"""Agent Search (Discovery Engine) knowledge retrieve — Foundry IQ analogue on GCP.

Product was formerly Vertex AI Search / AI Applications / Agent Builder.
API endpoint remains discoveryengine.googleapis.com.
"""

from __future__ import annotations

import os
from typing import Any

from google.api_core.client_options import ClientOptions
from google.cloud import discoveryengine_v1 as discoveryengine

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.index import Chunk
from agent_context.settings import Settings


class AgentSearchError(RuntimeError):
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
        raise AgentSearchError("GCP_PROJECT required")
    return p


def _location(settings: Settings) -> str:
    return (
        settings.gcp_agent_search_location
        or os.environ.get("GCP_AGENT_SEARCH_LOCATION")
        or "global"
    ).strip()


def _data_store_id(settings: Settings) -> str:
    ds = (
        settings.gcp_agent_search_data_store_id
        or os.environ.get("GCP_AGENT_SEARCH_DATA_STORE_ID")
        or ""
    ).strip()
    if not ds:
        raise AgentSearchError(
            "GCP_AGENT_SEARCH_DATA_STORE_ID required — run gcp/scripts/setup-agent-search.sh"
        )
    return ds


def _engine_id(settings: Settings) -> str:
    return (
        settings.gcp_agent_search_engine_id
        or os.environ.get("GCP_AGENT_SEARCH_ENGINE_ID")
        or ""
    ).strip()


def _client_options(location: str) -> ClientOptions | None:
    if location == "global":
        return None
    return ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")


def _serving_config(settings: Settings) -> str:
    project = _project(settings)
    location = _location(settings)
    engine = _engine_id(settings)
    data_store = _data_store_id(settings)
    if engine:
        return (
            f"projects/{project}/locations/{location}/collections/default_collection/"
            f"engines/{engine}/servingConfigs/default_search"
        )
    return (
        f"projects/{project}/locations/{location}/collections/default_collection/"
        f"dataStores/{data_store}/servingConfigs/default_search"
    )


def _kb_from_uri(uri: str) -> str:
    # gs://bucket/agent-search/{kb_or_policy_id}/...
    marker = "/agent-search/"
    if marker in uri:
        rest = uri.split(marker, 1)[1]
        return rest.split("/", 1)[0].strip()
    return ""


def _result_to_chunk(result: Any, score: float) -> Chunk | None:
    doc = getattr(result, "document", None) or result
    struct = dict(getattr(doc, "struct_data", None) or {})
    derived = getattr(doc, "derived_struct_data", None)
    derived_d = dict(derived) if derived else {}

    text = ""
    snippets = derived_d.get("snippets") or []
    for sn in snippets:
        if isinstance(sn, dict) and sn.get("snippet"):
            text = sn["snippet"]
            break
        val = getattr(sn, "snippet", None)
        if val:
            text = val
            break
    if not text:
        text = str(struct.get("text") or struct.get("content") or "").strip()
    if not text:
        content = getattr(doc, "content", None)
        raw = getattr(content, "raw_bytes", None) if content else None
        if raw:
            try:
                text = bytes(raw).decode("utf-8", errors="replace").strip()
            except Exception:
                text = ""
    if not text:
        return None

    uri = str(
        struct.get("uri")
        or derived_d.get("link")
        or getattr(getattr(doc, "content", None), "uri", None)
        or ""
    )
    kb_id = str(struct.get("kb_or_policy_id") or derived_d.get("kb_or_policy_id") or "")
    if not kb_id:
        kb_id = _kb_from_uri(uri)
    if not kb_id:
        doc_id = str(getattr(doc, "id", None) or "")
        # ids like kb-eng-runbooks-checkout-rollback-0
        for prefix in ("kb-", "pol-"):
            if doc_id.startswith(prefix):
                # take up to last meaningful segment before chunk suffix
                parts = doc_id.split("-")
                # heuristic: pol-budget-0 → pol-budget; kb-eng-runbooks-... → kb-eng-runbooks
                if doc_id.startswith("pol-") and len(parts) >= 2:
                    kb_id = "-".join(parts[:2]) if parts[-1].isdigit() else doc_id
                elif doc_id.startswith("kb-"):
                    # kb-eng-runbooks-checkout-rollback-0 → kb-eng-runbooks
                    if "runbooks" in doc_id:
                        kb_id = "kb-eng-runbooks"
                    elif "private-notes" in doc_id or "private" in doc_id:
                        kb_id = "kb-eng-private-notes"
                    elif "finance" in doc_id:
                        kb_id = "kb-mgr-finance"
                    elif "hr" in doc_id:
                        kb_id = "kb-mgr-only-hr"
                    elif "shared" in doc_id or "product" in doc_id:
                        kb_id = "kb-shared-product"
                    elif "dual-grant" in doc_id:
                        kb_id = "kb-dual-grant-demo"
    if not kb_id:
        return None

    title = str(struct.get("title") or derived_d.get("title") or kb_id)
    chunk_id = str(struct.get("chunk_id") or getattr(doc, "id", None) or kb_id)
    return Chunk(
        chunk_id=chunk_id,
        source_id=str(struct.get("source_id") or uri or kb_id),
        title=title,
        uri=uri,
        text=text,
        kind="policy" if kb_id.startswith("pol-") else "knowledge",
        kb_or_policy_id=kb_id,
        score=float(score),
    )


def retrieve(settings: Settings, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
    allowed = _allowed_ids(settings, principal)
    if not allowed:
        return []

    location = _location(settings)
    client = discoveryengine.SearchServiceClient(client_options=_client_options(location))
    serving = _serving_config(settings)

    # Standard edition: snippets only (extractive answers need Enterprise).
    # ACL is enforced client-side: custom struct fields need a registered schema
    # before Discovery Engine filter expressions accept them.
    request: dict[str, Any] = {
        "serving_config": serving,
        "query": query,
        "page_size": max(top_k * 3, 15),
        "content_search_spec": discoveryengine.SearchRequest.ContentSearchSpec(
            snippet_spec=discoveryengine.SearchRequest.ContentSearchSpec.SnippetSpec(
                return_snippet=True
            ),
        ),
    }

    try:
        response = client.search(request=discoveryengine.SearchRequest(**request))
    except Exception as e:
        raise AgentSearchError(f"Agent Search failed: {e}") from e

    chunks: list[Chunk] = []
    seen: set[str] = set()
    for i, result in enumerate(response.results or []):
        score = 1.0 / (1.0 + i)
        ch = _result_to_chunk(result, score)
        if not ch:
            continue
        if ch.kb_or_policy_id not in allowed:
            continue
        dedupe = f"{ch.kb_or_policy_id}:{ch.chunk_id}"
        if dedupe in seen:
            continue
        seen.add(dedupe)
        chunks.append(ch)
        if len(chunks) >= top_k:
            break
    return chunks
