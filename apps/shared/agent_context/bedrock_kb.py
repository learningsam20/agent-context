"""Amazon Bedrock Knowledge Bases retrieve — Azure Foundry IQ analogue."""

from __future__ import annotations

import re
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.index import Chunk
from agent_context.settings import Settings


class BedrockKBError(RuntimeError):
    pass


_KB_ID_RE = re.compile(
    r"\b(kb-[a-z0-9-]+|pol-[a-z0-9-]+|kb_[a-z0-9_]+|pol_[a-z0-9_]+)\b",
    re.I,
)


def _allowed_ids(settings: Settings, principal: Principal) -> set[str]:
    acl = load_acl(settings.acl_path)
    return {
        e["id"]
        for e in (accessible_policies(acl, principal) + accessible_kbs(acl, principal))
    }


def _infer_kb_id(text: str, uri: str, metadata: dict[str, Any]) -> str:
    # Bedrock flattens .metadata.json attributes onto the result metadata map
    for key in (
        "kb_or_policy_id",
        "kbId",
        "x-amz-bedrock-kb-source-uri",
        "source_id",
        "source_path",
    ):
        v = metadata.get(key)
        if isinstance(v, str) and v.strip():
            if v.startswith(("kb-", "pol-")):
                return v
            m = _KB_ID_RE.search(v)
            if m:
                return m.group(1).replace("_", "-")
            # source_path like knowledge/eng-runbooks/foo.md
            if "/" in v or v.endswith(".md"):
                for hint, kid in (
                    ("eng-runbooks", "kb-eng-runbooks"),
                    ("eng-private", "kb-eng-private-notes"),
                    ("mgr-finance", "kb-mgr-finance"),
                    ("mgr-hr", "kb-mgr-only-hr"),
                    ("shared-product", "kb-shared-product"),
                    ("dual-grant", "kb-dual-grant-demo"),
                    ("oncall", "pol-oncall"),
                    ("budget", "pol-budget"),
                    ("change-management", "pol-change-mgmt"),
                    ("code-of-conduct", "pol-code-of-conduct"),
                    ("hiring", "pol-hiring"),
                    ("secret-handling", "pol-secret-handling"),
                ):
                    if hint in v:
                        return kid
    for blob in (uri, text[:500]):
        m = _KB_ID_RE.search(blob or "")
        if m:
            return m.group(1).replace("_", "-")
    # Path heuristics from seed layout: knowledge/eng-runbooks → kb-eng-runbooks
    if "eng-runbooks" in (uri or "") or "eng-runbooks" in text[:200]:
        return "kb-eng-runbooks"
    if "mgr-finance" in (uri or ""):
        return "kb-mgr-finance"
    if "eng-private" in (uri or ""):
        return "kb-eng-private-notes"
    if "mgr-hr" in (uri or ""):
        return "kb-mgr-only-hr"
    if "shared-product" in (uri or ""):
        return "kb-shared-product"
    if "dual-grant" in (uri or ""):
        return "kb-dual-grant-demo"
    if "oncall" in (uri or "").lower():
        return "pol-oncall"
    if "budget" in (uri or "").lower():
        return "pol-budget"
    if "change-management" in (uri or "") or "change_management" in (uri or ""):
        return "pol-change-mgmt"
    if "code-of-conduct" in (uri or ""):
        return "pol-code-of-conduct"
    if "hiring" in (uri or ""):
        return "pol-hiring"
    if "secret" in (uri or ""):
        return "pol-secret-handling"
    return ""


def retrieve(settings: Settings, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
    kb_id = (settings.aws_bedrock_kb_id or "").strip()
    if not kb_id:
        raise BedrockKBError("AWS_BEDROCK_KB_ID required — run aws/scripts/setup-bedrock-kb.sh")

    region = settings.aws_region or "us-east-1"
    allowed = _allowed_ids(settings, principal)
    client = boto3.client("bedrock-agent-runtime", region_name=region)

    try:
        resp = client.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={
                "vectorSearchConfiguration": {
                    "numberOfResults": max(top_k * 3, 12),
                }
            },
        )
    except (ClientError, BotoCoreError) as e:
        raise BedrockKBError(f"Bedrock retrieve failed: {e}") from e

    chunks: list[Chunk] = []
    for i, result in enumerate(resp.get("retrievalResults") or []):
        content = result.get("content") or {}
        text = content.get("text") if isinstance(content, dict) else str(content or "")
        text = (text or "").strip()
        if not text:
            continue
        loc = result.get("location") or {}
        s3 = loc.get("s3Location") or {}
        uri = s3.get("uri") or loc.get("webLocation", {}).get("url") or ""
        meta = result.get("metadata") or {}
        kb_or_policy = _infer_kb_id(text, uri, meta)
        if kb_or_policy and kb_or_policy not in allowed:
            continue
        if not kb_or_policy:
            # No ACL tag → deny by default for AWS cloud mode (match Foundry filter intent)
            continue
        score = float(result.get("score") or 0)
        title = str(meta.get("title") or uri.split("/")[-1] or kb_or_policy)
        chunks.append(
            Chunk(
                chunk_id=str(meta.get("x-amz-bedrock-kb-chunk-id") or f"aws-kb-{i}"),
                source_id=str(meta.get("x-amz-bedrock-kb-source-uri") or uri or kb_or_policy),
                title=title,
                uri=str(uri),
                text=text,
                kind="policy" if kb_or_policy.startswith("pol-") else "knowledge",
                kb_or_policy_id=kb_or_policy,
                score=score,
            )
        )
        if len(chunks) >= top_k:
            break
    return chunks
