"""Cloud provider selection via CLOUD_TARGET."""

from __future__ import annotations

from agent_context.cloud.base import CloudProvider
from agent_context.settings import Settings, get_settings


def get_provider(settings: Settings | None = None) -> CloudProvider:
    s = settings or get_settings()
    target = (s.cloud_target or "local").lower().strip()
    if target in ("local", "dev"):
        from agent_context.cloud.local_provider import LocalProvider

        return LocalProvider(s)
    if target == "azure":
        from agent_context.cloud.azure_provider import AzureProvider

        return AzureProvider(s)
    if target == "gcp":
        from agent_context.cloud.gcp_provider import GcpProvider

        return GcpProvider(s)
    if target == "aws":
        from agent_context.cloud.aws_provider import AwsProvider

        return AwsProvider(s)
    raise ValueError(f"Unknown CLOUD_TARGET={s.cloud_target!r}; use local|azure|gcp|aws")


__all__ = ["CloudProvider", "get_provider"]
