from __future__ import annotations

import os
from typing import Any

from agent_context.acl import Principal
from agent_context.agent_search import AgentSearchError, retrieve as agent_search_retrieve
from agent_context.cloud.base import CloudProvider
from agent_context.firestore_kb import FirestoreKBError, retrieve as firestore_retrieve
from agent_context.index import Chunk
from agent_context.memory_bank import MemoryBankError, MemoryBankStore
from agent_context.settings import Settings


class GcpProvider(CloudProvider):
    """GCP backends: Secret Manager, Agent Search, Memory Bank.

    Knowledge default is Agent Search (formerly Vertex AI Search) — Foundry IQ analogue.
    Firestore + embed presets remains an optional interim fallback.
    """

    name = "gcp"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.project = settings.gcp_project or os.environ.get("GCP_PROJECT") or ""
        self.location = settings.gcp_location or os.environ.get("GCP_LOCATION") or "us-central1"
        self.secret_prefix = (
            settings.gcp_secrets_prefix
            or os.environ.get("GCP_SECRETS_PREFIX")
            or "agent-context"
        )
        self.require_cloud = (
            os.environ.get("GCP_REQUIRE_CLOUD_SERVICES", "true").lower() in ("1", "true", "yes")
            or settings.gcp_require_cloud_services
        )
        self.knowledge_backend = (
            os.environ.get("GCP_KNOWLEDGE_BACKEND")
            or settings.gcp_knowledge_backend
            or "agent-search"
        ).strip().lower()
        self._memory: MemoryBankStore | None = None

    def info(self) -> dict[str, Any]:
        if self.knowledge_backend in ("firestore-openrouter", "firestore"):
            search = "firestore-vector"
        elif self.knowledge_backend in ("vertex-vector-search", "vertex", "vector-search"):
            search = "vertex-vector-search"
        else:
            search = "agent-search"
        return {
            "provider": self.name,
            "vault": "secret-manager",
            "project": self.project or None,
            "location": self.location,
            "secrets_prefix": self.secret_prefix,
            "search": search,
            "knowledge_backend": self.knowledge_backend,
            "agent_search_data_store_id": (
                self.settings.gcp_agent_search_data_store_id
                or os.environ.get("GCP_AGENT_SEARCH_DATA_STORE_ID")
                or None
            ),
            "agent_search_engine_id": (
                self.settings.gcp_agent_search_engine_id
                or os.environ.get("GCP_AGENT_SEARCH_ENGINE_ID")
                or None
            ),
            "firestore_collection": (
                self.settings.gcp_firestore_collection
                or os.environ.get("GCP_FIRESTORE_COLLECTION")
                or "agent_context_chunks"
            ),
            "memory": "vertex-memory-bank",
            "memory_bank_engine_id": self.settings.gcp_memory_bank_engine_id or None,
            "require_cloud": self.require_cloud,
            "mode": "gcp-agent-engine",
        }

    def get_secret(self, key: str, default: str | None = None) -> str | None:
        env_val = os.environ.get(key)
        if env_val:
            return env_val
        if not self.project:
            if self.require_cloud and key in ("OPENROUTER_API_KEY",):
                raise RuntimeError("GCP_PROJECT required for Secret Manager")
            return default
        try:
            from google.cloud import secretmanager

            client = secretmanager.SecretManagerServiceClient()
            candidates = [
                os.environ.get("GCP_OPENROUTER_SECRET_ID") or "",
                f"{self.secret_prefix}-OPENROUTER-API-KEY",
                f"{self.secret_prefix}-{key}",
                f"{self.secret_prefix}-{key.replace('_', '-')}",
                key,
            ]
            for secret_id in candidates:
                if not secret_id:
                    continue
                name = f"projects/{self.project}/secrets/{secret_id}/versions/latest"
                try:
                    return client.access_secret_version(request={"name": name}).payload.data.decode(
                        "utf-8"
                    )
                except Exception:
                    continue
        except Exception:
            if self.require_cloud and key in ("OPENROUTER_API_KEY",):
                raise
        return os.environ.get(key, default)

    def search(self, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
        if self.knowledge_backend in ("firestore-openrouter", "firestore"):
            try:
                return firestore_retrieve(self.settings, principal, query, top_k=top_k)
            except FirestoreKBError:
                if self.require_cloud:
                    raise
                raise
        try:
            return agent_search_retrieve(self.settings, principal, query, top_k=top_k)
        except AgentSearchError:
            if self.require_cloud:
                raise
            raise

    def memory(self) -> MemoryBankStore:
        if self._memory is None:
            try:
                self._memory = MemoryBankStore(self.settings)
            except MemoryBankError:
                if self.require_cloud:
                    raise
                raise
        return self._memory
