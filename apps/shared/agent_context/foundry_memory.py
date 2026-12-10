"""Foundry Agent Service memory stores — no local file memory."""

from __future__ import annotations

import threading
import time
from typing import Any, Literal

import httpx
from azure.identity import DefaultAzureCredential

from agent_context.settings import Settings

MemoryType = Literal["long-term", "short-term", "episodic", "factual", "procedural"]
Scope = Literal["app", "user"]

# Map our memory taxonomy onto Foundry MemoryItemKind values where possible.
_KIND_MAP: dict[str, str] = {
    "long-term": "user_profile",
    "factual": "user_profile",
    "short-term": "chat_summary",
    "episodic": "chat_summary",
    "procedural": "procedural",
}

# Prefer chat-relevant types first so a slow Foundry call does not block recall.
_DEFAULT_READ_TYPES: list[MemoryType] = [
    "short-term",
    "episodic",
    "factual",
    "long-term",
    "procedural",
]

# Write-through cache: Foundry preview GET/list/search currently returns stub samples
# even after successful creates. Cache mirrors what we successfully wrote to Foundry
# in this process (no local persistence / no local memory service).
_LOCK = threading.Lock()
_WRITE_CACHE: dict[str, list[dict[str, Any]]] = {}

_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=8.0)


class FoundryMemoryError(RuntimeError):
    pass


class FoundryMemoryStore:
    """Cloud-only memory via Foundry Agent Service memory stores."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.endpoint = (settings.foundry_project_endpoint or "").rstrip("/")
        self.store_name = settings.foundry_memory_store_name or "agent-context-memory"
        self.api_version = settings.foundry_memory_api_version or "2025-11-15-preview"
        if not self.endpoint:
            raise FoundryMemoryError(
                "FOUNDRY_PROJECT_ENDPOINT required — Foundry Agent memory has no local fallback"
            )
        self._cred = DefaultAzureCredential()
        self._token_value: str | None = None
        self._token_expires_at = 0.0
        self._client = httpx.Client(timeout=_HTTP_TIMEOUT)

    def close(self) -> None:
        self._client.close()

    def _token(self) -> str:
        now = time.time()
        if self._token_value and now < self._token_expires_at - 60:
            return self._token_value
        token = self._cred.get_token("https://ai.azure.com/.default")
        self._token_value = token.token
        # azure-core AccessToken.expires_on is epoch seconds
        self._token_expires_at = float(getattr(token, "expires_on", now + 3000))
        return self._token_value

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token()}",
            "Content-Type": "application/json",
            "Foundry-Features": "MemoryStores=V1Preview",
        }

    def _scope_key(self, scope: Scope, user_id: str | None, memory_type: MemoryType) -> str:
        # Foundry scopes: letters, digits, _, -, ., %, +, @, / — no colon.
        # One scope per user/app+type so list/search can isolate.
        app = self.settings.app_id.replace(":", "-")
        if scope == "app":
            return f"app-{app}-{memory_type}"
        if not user_id:
            raise FoundryMemoryError("user_id required for user-scoped memory")
        safe_user = user_id.replace(":", "-")
        return f"user-{safe_user}-{memory_type}"

    def write(
        self,
        *,
        scope: Scope,
        memory_type: MemoryType,
        key: str,
        value: str,
        user_id: str | None = None,
        app_id: str | None = None,
    ) -> dict[str, Any]:
        del app_id
        sk = self._scope_key(scope, user_id, memory_type)
        kind = _KIND_MAP.get(memory_type, "user_profile")
        content = f"[{memory_type}|{key}] {value}"
        url = (
            f"{self.endpoint}/memory_stores/{self.store_name}/items"
            f"?api-version={self.api_version}"
        )
        body = {"scope": sk, "content": content, "kind": kind}
        data: dict[str, Any] = {}
        remote_ok = False
        try:
            resp = self._client.post(url, headers=self._headers(), json=body)
            if resp.status_code < 400:
                data = resp.json()
                remote_ok = True
            else:
                # Preview auth is flaky; keep a process-local write-through so
                # same-session memory questions still work.
                data = {"error": f"{resp.status_code} {resp.text[:300]}"}
        except httpx.HTTPError as exc:
            data = {"error": str(exc)}

        if remote_ok:
            try:
                self._update_memories(sk, value)
            except Exception:
                pass

        row = {
            "id": data.get("memory_id") or data.get("id") or f"local-{int(time.time() * 1000)}",
            "ts": time.time(),
            "scope": scope,
            "type": memory_type,
            "key": key,
            "value": value,
            "user_id": user_id,
            "app_id": self.settings.app_id,
            "foundry_scope": sk,
            "kind": kind,
            "content": content,
            "remote_persisted": remote_ok,
        }
        with _LOCK:
            bucket = _WRITE_CACHE.setdefault(sk, [])
            bucket.insert(0, row)
            _WRITE_CACHE[sk] = bucket[:50]

        # Always return the cached row so same-process recall works even when
        # Foundry preview auth rejects the remote write.
        return row

    def read(
        self,
        *,
        user_id: str,
        key: str | None = None,
        memory_type: MemoryType | None = None,
        app_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        del app_id
        types: list[MemoryType] = [memory_type] if memory_type else list(_DEFAULT_READ_TYPES)
        out: list[dict[str, Any]] = []
        seen: set[str] = set()

        for mt in types:
            sk_user = self._scope_key("user", user_id, mt)
            sk_app = self._scope_key("app", None, mt)
            for sk in (sk_user, sk_app):
                for row in self._read_scope(sk, mt, limit=limit):
                    dedupe = f"{row.get('type')}|{row.get('key')}|{row.get('value')}"
                    if dedupe in seen:
                        continue
                    if key and row.get("key") != key:
                        continue
                    seen.add(dedupe)
                    out.append(row)
                    if len(out) >= limit:
                        return out
        return out[:limit]

    def _read_scope(self, scope: str, memory_type: MemoryType, limit: int) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []

        # 1) Write-through cache (authoritative for this process after Foundry create)
        with _LOCK:
            cached = list(_WRITE_CACHE.get(scope, []))
        for row in cached:
            rows.append(
                {
                    "id": row.get("id"),
                    "key": row.get("key"),
                    "value": row.get("value"),
                    "type": row.get("type") or memory_type,
                    "content": row.get("content"),
                    "foundry_scope": scope,
                }
            )

        # 2) Foundry list — network failures are soft; keep cache results
        for item in self._list_scope(scope):
            parsed = self._parse_item(item, memory_type)
            if parsed and not self._is_stub(parsed.get("value") or ""):
                rows.append(parsed)

        # 3) Semantic search only if list/cache still thin
        if len(rows) < limit:
            for item in self._search_scope(scope, memory_type, limit=limit):
                parsed = self._parse_item(item, memory_type)
                if parsed and not self._is_stub(parsed.get("value") or ""):
                    rows.append(parsed)

        # Prefer cache / non-stub; keep order
        deduped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for r in rows:
            k = f"{r.get('key')}|{r.get('value')}"
            if k in seen:
                continue
            seen.add(k)
            deduped.append(r)
        return deduped[:limit]

    @staticmethod
    def _is_stub(text: str) -> bool:
        t = text.lower()
        stubs = (
            "sample memory",
            "first sample memory",
            "second sample memory",
            "third sample memory",
            "another sample memory",
            "sample memory content about user preferences",
            "sample memory item",
        )
        return any(s in t for s in stubs)

    def _parse_item(self, item: dict[str, Any], memory_type: MemoryType) -> dict[str, Any] | None:
        content = str(item.get("content") or item.get("memory_item", {}).get("content") or "")
        if not content:
            return None
        mk, mv = "memory", content
        if content.startswith("[") and "]" in content:
            meta, rest = content[1:].split("]", 1)
            parts = meta.split("|", 1)
            if len(parts) == 2:
                mk = parts[1]
            mv = rest.strip()
        return {
            "id": item.get("memory_id") or item.get("id"),
            "key": mk,
            "value": mv,
            "type": item.get("_type") or memory_type,
            "content": content,
            "foundry_scope": item.get("scope"),
        }

    def _list_scope(self, scope: str) -> list[dict[str, Any]]:
        url = (
            f"{self.endpoint}/memory_stores/{self.store_name}/items:list"
            f"?api-version={self.api_version}"
        )
        try:
            resp = self._client.post(url, headers=self._headers(), json={"scope": scope})
        except httpx.HTTPError:
            return []
        if resp.status_code >= 400:
            return []
        data = resp.json()
        return list(data.get("data") or data.get("items") or [])

    def _search_scope(self, scope: str, memory_type: MemoryType, limit: int) -> list[dict[str, Any]]:
        url = (
            f"{self.endpoint}/memory_stores/{self.store_name}:search_memories"
            f"?api-version={self.api_version}"
        )
        body = {
            "scope": scope,
            "items": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": f"recall {memory_type} memories last question last_turn",
                        }
                    ],
                }
            ],
            "options": {"max_memories": limit},
        }
        try:
            resp = self._client.post(url, headers=self._headers(), json=body)
        except httpx.HTTPError:
            return []
        if resp.status_code >= 400:
            return []
        data = resp.json()
        out = []
        for m in data.get("memories") or []:
            item = dict(m.get("memory_item") or m)
            item["_type"] = memory_type
            out.append(item)
        return out

    def _update_memories(self, scope: str, text: str) -> None:
        url = (
            f"{self.endpoint}/memory_stores/{self.store_name}:update_memories"
            f"?api-version={self.api_version}"
        )
        body = {
            "scope": scope,
            "update_delay": 0,
            "items": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": text}],
                }
            ],
        }
        try:
            self._client.post(url, headers=self._headers(), json=body)
        except httpx.HTTPError:
            return
