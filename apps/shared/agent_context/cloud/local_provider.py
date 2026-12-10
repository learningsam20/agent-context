from __future__ import annotations

import os
from typing import Any

from agent_context.acl import Principal
from agent_context.cloud.base import CloudProvider
from agent_context.index import Chunk, search as file_search
from agent_context.memory import MemoryStore
from agent_context.settings import Settings


class LocalProvider(CloudProvider):
    name = "local"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._memory = MemoryStore(settings)

    def info(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "vault": "env/.env (non-secrets) + local HMAC",
            "search": "file index (data/index)",
            "memory": str(self.settings.memory_dir),
            "mode": "offline-dev",
        }

    def get_secret(self, key: str, default: str | None = None) -> str | None:
        return os.environ.get(key, default)

    def search(self, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
        return file_search(self.settings, principal, query, top_k=top_k)

    def memory(self) -> MemoryStore:
        return self._memory
