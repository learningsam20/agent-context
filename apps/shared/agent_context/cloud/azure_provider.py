from __future__ import annotations

import os
from typing import Any

from agent_context.acl import Principal
from agent_context.cloud.base import CloudProvider
from agent_context.foundry_iq import FoundryIQError, retrieve as foundry_iq_retrieve
from agent_context.foundry_memory import FoundryMemoryError, FoundryMemoryStore
from agent_context.index import Chunk
from agent_context.settings import Settings


class AzureProvider(CloudProvider):
    """Azure backends: Foundry IQ for knowledge, Foundry Agent memory, Key Vault for secrets.

    No local file fallbacks when AZURE_REQUIRE_CLOUD_SERVICES=true (default for azure runs).
    """

    name = "azure"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.vault_url = (os.environ.get("AZURE_KEY_VAULT_URL") or settings.azure_key_vault_url or "").rstrip("/")
        self.search_endpoint = (
            os.environ.get("AZURE_SEARCH_ENDPOINT") or settings.azure_search_endpoint or ""
        ).rstrip("/")
        self.search_key = os.environ.get("AZURE_SEARCH_API_KEY") or settings.azure_search_api_key or ""
        self.tenant_id = os.environ.get("AZURE_TENANT_ID") or settings.azure_tenant_id or ""
        self.require_cloud = (
            os.environ.get("AZURE_REQUIRE_CLOUD_SERVICES", "true").lower() in ("1", "true", "yes")
        )
        self._memory: FoundryMemoryStore | None = None

    def info(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "vault": "key-vault" if self.vault_url else "missing",
            "vault_url": self.vault_url or None,
            "search": "foundry-iq",
            "search_endpoint": self.search_endpoint or None,
            "foundry_iq_kb": self.settings.azure_foundry_iq_kb,
            "memory": "foundry-agent-memory",
            "foundry_project": self.settings.foundry_project_endpoint or None,
            "tenant_id_set": bool(self.tenant_id),
            "require_cloud": self.require_cloud,
            "mode": "azure-foundry",
        }

    def get_secret(self, key: str, default: str | None = None) -> str | None:
        if not self.vault_url:
            if self.require_cloud:
                raise RuntimeError("AZURE_KEY_VAULT_URL required (no local secret fallback)")
            return os.environ.get(key, default)
        try:
            from azure.identity import DefaultAzureCredential
            from azure.keyvault.secrets import SecretClient

            client = SecretClient(vault_url=self.vault_url, credential=DefaultAzureCredential())
            name = key.replace("_", "-")
            return client.get_secret(name).value
        except Exception:
            if self.require_cloud:
                raise
            return os.environ.get(key, default)

    def search(self, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
        try:
            return foundry_iq_retrieve(self.settings, principal, query, top_k=top_k)
        except FoundryIQError:
            if self.require_cloud:
                raise
            raise

    def memory(self) -> FoundryMemoryStore:
        if self._memory is None:
            try:
                self._memory = FoundryMemoryStore(self.settings)
            except FoundryMemoryError:
                if self.require_cloud:
                    raise
                raise
        return self._memory
