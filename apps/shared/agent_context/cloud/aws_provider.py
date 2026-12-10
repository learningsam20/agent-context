from __future__ import annotations

import os
from typing import Any

from agent_context.acl import Principal
from agent_context.agentcore_memory import AgentCoreMemoryError, AgentCoreMemoryStore
from agent_context.aoss_kb import AossKBError, retrieve as aoss_retrieve
from agent_context.bedrock_kb import BedrockKBError, retrieve as bedrock_kb_retrieve
from agent_context.cloud.base import CloudProvider
from agent_context.index import Chunk
from agent_context.settings import Settings


class AwsProvider(CloudProvider):
    """AWS backends: Secrets Manager, AOSS (+ optional Bedrock KB), AgentCore Memory.

    Knowledge default is OpenSearch Serverless + OpenRouter embeds (BM25 fallback),
    because Bedrock KB ingest needs Titan/Cohere embed RPM which may be 0 on the account.
    Set AWS_KNOWLEDGE_BACKEND=bedrock-kb once quota is available.
    """

    name = "aws"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.region = settings.aws_region or os.environ.get("AWS_REGION") or "us-east-1"
        self.secrets_prefix = (
            settings.aws_secrets_prefix
            or os.environ.get("AWS_SECRETS_PREFIX")
            or "agent-context"
        )
        self.require_cloud = (
            os.environ.get("AWS_REQUIRE_CLOUD_SERVICES", "true").lower() in ("1", "true", "yes")
            or settings.aws_require_cloud_services
        )
        self.knowledge_backend = (
            os.environ.get("AWS_KNOWLEDGE_BACKEND")
            or settings.aws_knowledge_backend
            or "aoss-openrouter"
        ).strip().lower()
        self._memory: AgentCoreMemoryStore | None = None

    def info(self) -> dict[str, Any]:
        search = (
            "bedrock-knowledge-bases"
            if self.knowledge_backend in ("bedrock-kb", "bedrock", "bedrock-knowledge-bases")
            else "opensearch-serverless"
        )
        return {
            "provider": self.name,
            "vault": "secrets-manager",
            "region": self.region,
            "secrets_prefix": self.secrets_prefix,
            "search": search,
            "knowledge_backend": self.knowledge_backend,
            "aoss_endpoint": (
                self.settings.aws_aoss_collection_endpoint
                or os.environ.get("AWS_AOSS_COLLECTION_ENDPOINT")
                or None
            ),
            "aoss_index": (
                self.settings.aws_aoss_index_name
                or os.environ.get("AWS_AOSS_INDEX_NAME")
                or "agent-context-chunks-384"
            ),
            "bedrock_kb_id": self.settings.aws_bedrock_kb_id or None,
            "memory": "bedrock-agentcore-memory",
            "agentcore_memory_id": self.settings.aws_agentcore_memory_id or None,
            "require_cloud": self.require_cloud,
            "mode": "aws-agentcore",
        }

    def get_secret(self, key: str, default: str | None = None) -> str | None:
        env_val = os.environ.get(key)
        if env_val:
            return env_val
        try:
            import boto3

            client = boto3.client("secretsmanager", region_name=self.region)
            candidates = [
                os.environ.get("AWS_OPENROUTER_SECRET_NAME") or "",
                f"{self.secrets_prefix}/{key}",
                f"{self.secrets_prefix}/{key.replace('_', '-')}",
                key,
                key.replace("_", "-"),
            ]
            for name in candidates:
                if not name:
                    continue
                try:
                    return client.get_secret_value(SecretId=name).get("SecretString")
                except Exception:
                    continue
        except Exception:
            if self.require_cloud and key in ("OPENROUTER_API_KEY",):
                raise
        if self.require_cloud and not default:
            return default
        return os.environ.get(key, default)

    def search(self, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
        if self.knowledge_backend in ("bedrock-kb", "bedrock", "bedrock-knowledge-bases"):
            try:
                return bedrock_kb_retrieve(self.settings, principal, query, top_k=top_k)
            except BedrockKBError:
                if self.require_cloud:
                    raise
                raise
        try:
            return aoss_retrieve(self.settings, principal, query, top_k=top_k)
        except AossKBError:
            if self.require_cloud:
                raise
            raise

    def memory(self) -> AgentCoreMemoryStore:
        if self._memory is None:
            try:
                self._memory = AgentCoreMemoryStore(self.settings)
            except AgentCoreMemoryError:
                if self.require_cloud:
                    raise
                raise
        return self._memory
