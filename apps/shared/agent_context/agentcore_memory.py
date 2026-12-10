"""Amazon Bedrock AgentCore Memory — Azure Foundry Memory analogue (no local file store)."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Literal

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from agent_context.settings import Settings

MemoryType = Literal["long-term", "short-term", "episodic", "factual", "procedural"]
Scope = Literal["app", "user"]

_DEFAULT_READ_TYPES: list[MemoryType] = [
    "short-term",
    "episodic",
    "factual",
    "long-term",
    "procedural",
]

_LOCK = threading.Lock()
_WRITE_CACHE: dict[str, list[dict[str, Any]]] = {}


class AgentCoreMemoryError(RuntimeError):
    pass


class AgentCoreMemoryStore:
    """Cloud-only memory via Bedrock AgentCore Memory (events + long-term records)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.region = settings.aws_region or "us-east-1"
        self.memory_id = (settings.aws_agentcore_memory_id or "").strip()
        if not self.memory_id:
            raise AgentCoreMemoryError(
                "AWS_AGENTCORE_MEMORY_ID required — run aws/scripts/setup-agentcore-memory.sh"
            )
        self._data = boto3.client("bedrock-agentcore", region_name=self.region)

    def write(
        self,
        *,
        scope: Scope,
        memory_type: MemoryType,
        key: str,
        value: str,
        user_id: str | None = None,
        app_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        del app_id
        actor = self._actor_id(scope, user_id)
        sid = self._session_id(session_id, memory_type, key)
        text = f"[{memory_type}|{key}] {value}"
        remote_ok = False
        event_id = ""
        try:
            resp = self._data.create_event(
                memoryId=self.memory_id,
                actorId=actor,
                sessionId=sid,
                eventTimestamp=datetime.now(timezone.utc),
                payload=[
                    {
                        "conversational": {
                            "content": {"text": text},
                            "role": "USER" if memory_type != "procedural" else "OTHER",
                        }
                    }
                ],
            )
            event_id = (resp.get("event") or {}).get("eventId") or ""
            remote_ok = True
        except (ClientError, BotoCoreError) as exc:
            # Same-process write-through when API is briefly unavailable
            event_id = f"local-{int(time.time() * 1000)}"
            err = str(exc)
        else:
            err = ""

        row = {
            "id": event_id,
            "ts": time.time(),
            "scope": scope,
            "type": memory_type,
            "key": key,
            "value": value,
            "user_id": user_id,
            "app_id": self.settings.app_id,
            "actor_id": actor,
            "session_id": sid,
            "remote_persisted": remote_ok,
            "error": err or None,
        }
        cache_key = f"{actor}|{sid}"
        with _LOCK:
            bucket = _WRITE_CACHE.setdefault(cache_key, [])
            bucket.insert(0, row)
            _WRITE_CACHE[cache_key] = bucket[:50]
        return row

    def read(
        self,
        *,
        user_id: str,
        key: str | None = None,
        memory_type: MemoryType | None = None,
        app_id: str | None = None,
        limit: int = 20,
        session_id: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        del app_id
        types: list[MemoryType] = [memory_type] if memory_type else list(_DEFAULT_READ_TYPES)
        out: list[dict[str, Any]] = []
        seen: set[str] = set()

        actor_user = self._actor_id("user", user_id)
        actor_app = self._actor_id("app", None)

        # Short-term / episodic: list recent events for session
        for actor in (actor_user, actor_app):
            for mt in types:
                sid = self._session_id(session_id, mt, key or "default")
                for row in self._list_events(actor, sid, mt, limit=limit):
                    dedupe = f"{row.get('type')}|{row.get('key')}|{row.get('value')}"
                    if dedupe in seen:
                        continue
                    if key and row.get("key") != key:
                        continue
                    seen.add(dedupe)
                    out.append(row)
                    if len(out) >= limit:
                        return out

        # Long-term / factual / preference: semantic retrieve
        if any(t in types for t in ("factual", "long-term", "procedural", "episodic")):
            q = query or key or "recent context preferences facts"
            for ns in (
                f"/agent-context/{actor_user}/factual/",
                f"/agent-context/{actor_user}/preferences/",
                f"/agent-context/{actor_user}/summaries/",
            ):
                for row in self._retrieve_long_term(ns, q, limit=limit):
                    dedupe = f"{row.get('type')}|{row.get('key')}|{row.get('value')}"
                    if dedupe in seen:
                        continue
                    seen.add(dedupe)
                    out.append(row)
                    if len(out) >= limit:
                        return out
        return out[:limit]

    def _list_events(
        self, actor: str, session_id: str, memory_type: MemoryType, limit: int
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        cache_key = f"{actor}|{session_id}"
        with _LOCK:
            for row in list(_WRITE_CACHE.get(cache_key, [])):
                if row.get("type") == memory_type or memory_type in _DEFAULT_READ_TYPES:
                    rows.append(
                        {
                            "id": row.get("id"),
                            "key": row.get("key"),
                            "value": row.get("value"),
                            "type": row.get("type") or memory_type,
                        }
                    )
        try:
            resp = self._data.list_events(
                memoryId=self.memory_id,
                actorId=actor,
                sessionId=session_id,
                maxResults=min(limit, 50),
                includePayloads=True,
            )
        except (ClientError, BotoCoreError):
            return rows[:limit]

        for ev in resp.get("events") or []:
            for parsed in self._parse_event(ev, memory_type):
                rows.append(parsed)
        return rows[:limit]

    def _retrieve_long_term(self, namespace: str, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            resp = self._data.retrieve_memory_records(
                memoryId=self.memory_id,
                namespacePath=namespace.rstrip("/") + "/",
                searchCriteria={"searchQuery": query, "topK": min(limit, 10)},
                maxResults=min(limit, 20),
            )
        except (ClientError, BotoCoreError, TypeError):
            # Some SDK versions want namespace= instead of namespacePath=
            try:
                resp = self._data.retrieve_memory_records(
                    memoryId=self.memory_id,
                    namespace=namespace.rstrip("/"),
                    searchCriteria={"searchQuery": query, "topK": min(limit, 10)},
                    maxResults=min(limit, 20),
                )
            except (ClientError, BotoCoreError):
                return []

        out: list[dict[str, Any]] = []
        for rec in resp.get("memoryRecordSummaries") or resp.get("memoryRecords") or []:
            content = (
                rec.get("content", {}).get("text")
                if isinstance(rec.get("content"), dict)
                else rec.get("content")
            ) or rec.get("text") or rec.get("memoryRecordSummary") or ""
            content = str(content)
            mk, mv = "memory", content
            if content.startswith("[") and "]" in content:
                meta, rest = content[1:].split("]", 1)
                parts = meta.split("|", 1)
                if len(parts) == 2:
                    mk = parts[1]
                mv = rest.strip()
            out.append(
                {
                    "id": rec.get("memoryRecordId") or rec.get("id"),
                    "key": mk,
                    "value": mv,
                    "type": "factual",
                    "score": rec.get("score"),
                }
            )
        return out

    @staticmethod
    def _parse_event(ev: dict[str, Any], memory_type: MemoryType) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for payload in ev.get("payload") or []:
            conv = payload.get("conversational") or {}
            content = conv.get("content") or {}
            text = content.get("text") if isinstance(content, dict) else str(content or "")
            if not text:
                continue
            mk, mv = "memory", text
            if text.startswith("[") and "]" in text:
                meta, rest = text[1:].split("]", 1)
                parts = meta.split("|", 1)
                mt = parts[0] if parts else memory_type
                mk = parts[1] if len(parts) == 2 else "memory"
                mv = rest.strip()
            else:
                mt = memory_type
            out.append(
                {
                    "id": ev.get("eventId"),
                    "key": mk,
                    "value": mv,
                    "type": mt,
                }
            )
        return out

    def _actor_id(self, scope: Scope, user_id: str | None) -> str:
        if scope == "app":
            return f"app-{self.settings.app_id}".replace(":", "-")[:255]
        if not user_id:
            raise AgentCoreMemoryError("user_id required for user-scoped memory")
        return user_id.replace(":", "-")[:255]

    def _session_id(self, session_id: str | None, memory_type: MemoryType, key: str) -> str:
        if session_id:
            safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in session_id)
            return safe[:100]
        # Group by type for short-term continuity when thread id unknown
        return f"{memory_type}-{key}"[:100].replace(" ", "-")
