from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from agent_context.acl import Principal
from agent_context.index import Chunk


class CloudProvider(ABC):
    """Same app contracts; cloud-native backends swap underneath."""

    name: str

    @abstractmethod
    def info(self) -> dict[str, Any]:
        """Health / capability snapshot for /health and UI."""

    @abstractmethod
    def get_secret(self, key: str, default: str | None = None) -> str | None:
        """Resolve secret from cloud vault (or local fallback)."""

    @abstractmethod
    def search(self, principal: Principal, query: str, top_k: int = 6) -> list[Chunk]:
        """ACL-aware retrieval against cloud-native search/index."""

    @abstractmethod
    def memory(self) -> Any:
        """App/user memory (Foundry Agent memory or local file store)."""
