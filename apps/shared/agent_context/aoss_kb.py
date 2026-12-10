"""OpenSearch Serverless knowledge retrieve — interim Foundry IQ / Bedrock KB stand-in.

Uses AOSS directly with OpenRouter embeddings (knn) when available, else BM25 on text.
Bedrock Knowledge Bases remain the long-term Foundry IQ analogue once embed quota exists.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.index import Chunk
from agent_context.embed_presets import EmbedPresetsError, embed_query_preset
from agent_context.openrouter_embed import OpenRouterEmbedError
from agent_context.settings import Settings

INDEX_NAME_DEFAULT = "agent-context-chunks-384"
VECTOR_FIELD = "embedding"


class AossKBError(RuntimeError):
    pass


def _allowed_ids(settings: Settings, principal: Principal) -> set[str]:
    acl = load_acl(settings.acl_path)
    return {
        e["id"]
        for e in (accessible_policies(acl, principal) + accessible_kbs(acl, principal))
    }


def _endpoint(settings: Settings) -> str:
    ep = (
        getattr(settings, "aws_aoss_collection_endpoint", None)
        or os.environ.get("AWS_AOSS_COLLECTION_ENDPOINT")
        or ""
    ).strip().rstrip("/")
    if ep:
        return ep if ep.startswith("http") else f"https://{ep}"
    raise AossKBError(
        "AWS_AOSS_COLLECTION_ENDPOINT required — run ./aws/scripts/provision.sh "
        "then ./aws/scripts/setup-aoss-index.sh"
    )


def _index_name(settings: Settings) -> str:
    return (
        getattr(settings, "aws_aoss_index_name", None)
        or os.environ.get("AWS_AOSS_INDEX_NAME")
        or INDEX_NAME_DEFAULT
    ).strip()


def _client(settings: Settings):
    try:
        from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection
    except ImportError as e:
        raise AossKBError("opensearch-py required: pip install opensearch-py requests-aws4auth") from e

    region = settings.aws_region or os.environ.get("AWS_REGION") or "us-east-1"
    endpoint = _endpoint(settings)
    host = urlparse(endpoint).hostname or endpoint.replace("https://", "").split("/")[0]
    session = boto3.Session(region_name=region)
    creds = session.get_credentials()
    if creds is None:
        raise AossKBError("No AWS credentials for AOSS")
    auth = AWSV4SignerAuth(creds, region, "aoss")
    return OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=60,
    )


def _hit_to_chunk(hit: dict[str, Any], score: float) -> Chunk | None:
    src = hit.get("_source") or {}
    text = (src.get("text") or "").strip()
    if not text:
        return None
    kb_id = str(src.get("kb_or_policy_id") or "")
    if not kb_id:
        return None
    return Chunk(
        chunk_id=str(src.get("chunk_id") or hit.get("_id") or kb_id),
        source_id=str(src.get("source_id") or src.get("uri") or kb_id),
        title=str(src.get("title") or kb_id),
        uri=str(src.get("uri") or ""),
        text=text,
        kind="policy" if kb_id.startswith("pol-") else "knowledge",
        kb_or_policy_id=kb_id,
        score=float(score),
    )


def retrieve(settings: Settings, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
    allowed = sorted(_allowed_ids(settings, principal))
    if not allowed:
        return []

    client = _client(settings)
    index = _index_name(settings)
    filter_clause: dict[str, Any] = {"terms": {"kb_or_policy_id.keyword": allowed}}

    body: dict[str, Any] | None = None
    mode = "bm25"
    try:
        vector = embed_query_preset(settings, query)
        body = {
            "size": max(top_k * 2, 12),
            "query": {
                "knn": {
                    VECTOR_FIELD: {
                        "vector": vector,
                        "k": max(top_k * 2, 12),
                        "filter": filter_clause,
                    }
                }
            },
        }
        mode = "knn"
    except (OpenRouterEmbedError, EmbedPresetsError):
        # Quota / preset miss → lexical search still ACL-filtered on AOSS
        body = {
            "size": max(top_k * 2, 12),
            "query": {
                "bool": {
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": ["text^2", "title", "kb_or_policy_id"],
                            }
                        }
                    ],
                    "filter": [filter_clause],
                }
            },
        }

    try:
        resp = client.search(index=index, body=body)
    except Exception as e:
        if mode == "knn":
            # Index may lack vectors yet — fall back to BM25 once
            body = {
                "size": max(top_k * 2, 12),
                "query": {
                    "bool": {
                        "must": [
                            {
                                "multi_match": {
                                    "query": query,
                                    "fields": ["text^2", "title", "kb_or_policy_id"],
                                }
                            }
                        ],
                        "filter": [filter_clause],
                    }
                },
            }
            try:
                resp = client.search(index=index, body=body)
                mode = "bm25-fallback"
            except Exception as e2:
                raise AossKBError(f"AOSS search failed ({mode}): {e2}") from e2
        else:
            raise AossKBError(f"AOSS search failed: {e}") from e

    chunks: list[Chunk] = []
    for hit in (resp.get("hits") or {}).get("hits") or []:
        ch = _hit_to_chunk(hit, float(hit.get("_score") or 0))
        if not ch:
            continue
        if ch.kb_or_policy_id not in set(allowed):
            continue
        chunks.append(ch)
        if len(chunks) >= top_k:
            break
    return chunks
