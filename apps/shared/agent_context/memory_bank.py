"""Vertex AI Agent Engine Memory Bank — Azure Foundry / AWS AgentCore Memory analogue."""

from __future__ import annotations

import threading
import time
from typing import Any, Literal

import google.auth
import google.auth.transport.requests
import httpx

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
_HTTP_TIMEOUT = httpx.Timeout(45.0, connect=10.0)


class MemoryBankError(RuntimeError):
    pass


class MemoryBankStore:
    """Cloud-only memory via Vertex AI Agent Engine Memory Bank."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.project = (settings.gcp_project or "").strip()
        self.location = (settings.gcp_location or "us-central1").strip()
        self.engine_id = (settings.gcp_memory_bank_engine_id or "").strip()
        if not self.project or not self.engine_id:
            raise MemoryBankError(
                "GCP_PROJECT and GCP_MEMORY_BANK_ENGINE_ID required — "
                "run gcp/scripts/setup-memory-bank.sh"
            )
        self.parent = (
            f"projects/{self.project}/locations/{self.location}/reasoningEngines/{self.engine_id}"
        )
        self._creds, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        self._client = httpx.Client(timeout=_HTTP_TIMEOUT)
        self._base = f"https://{self.location}-aiplatform.googleapis.com/v1beta1"

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        self._creds.refresh(google.auth.transport.requests.Request())
        token = self._creds.token
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
            "x-goog-user-project": self.project,
        }

    def _scope(self, scope: Scope, user_id: str | None) -> dict[str, str]:
        out = {"app_id": self.settings.app_id}
        if scope == "user":
            out["user_id"] = user_id or "unknown"
        else:
            out["user_id"] = f"app:{self.settings.app_id}"
        return out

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
        del app_id, session_id
        scope_map = self._scope(scope, user_id)
        fact = f"[{memory_type}|{key}] {value}"
        remote_ok = False
        memory_name = f"local-{int(time.time() * 1000)}"
        err = ""
        # Write-through cache first so same-process reads work without waiting on the LRO.
        row = {
            "id": memory_name,
            "name": "",
            "ts": time.time(),
            "scope": scope,
            "type": memory_type,
            "key": key,
            "value": value,
            "user_id": user_id,
            "app_id": self.settings.app_id,
            "remote_persisted": False,
            "error": None,
        }
        cache_key = "|".join(f"{k}={v}" for k, v in sorted(scope_map.items()))
        with _LOCK:
            bucket = _WRITE_CACHE.setdefault(cache_key, [])
            bucket.insert(0, row)
            _WRITE_CACHE[cache_key] = bucket[:50]

        try:
            resp = self._client.post(
                f"{self._base}/{self.parent}/memories:generate",
                headers=self._headers(),
                json={
                    "scope": scope_map,
                    "directMemoriesSource": {"directMemories": [{"fact": fact}]},
                    "disableConsolidation": True,
                },
            )
            if resp.status_code >= 400:
                raise MemoryBankError(f"generate {resp.status_code}: {resp.text[:400]}")
            # Do not block the chat turn on Memory Bank LRO completion.
            remote_ok = True
            op_name = (resp.json() or {}).get("name") or ""
            row["name"] = op_name
            row["remote_persisted"] = True
            row["error"] = None
        except Exception as exc:  # noqa: BLE001 — mirror AgentCore write-through
            err = str(exc)
            row["error"] = err
            row["remote_persisted"] = False
        return row

    def _wait_op(self, op_name: str, timeout_s: float = 60.0) -> dict[str, Any]:
        deadline = time.time() + timeout_s
        path = op_name if op_name.startswith("projects/") else f"{self.parent}/operations/{op_name}"
        # operations may be under reasoningEngines/.../operations/...
        while time.time() < deadline:
            resp = self._client.get(f"{self._base}/{path}", headers=self._headers())
            if resp.status_code >= 400:
                raise MemoryBankError(f"op get {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            if data.get("done"):
                if data.get("error"):
                    raise MemoryBankError(str(data["error"]))
                return data
            time.sleep(1.0)
        raise MemoryBankError(f"operation timed out: {op_name}")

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
        del app_id, session_id
        types = [memory_type] if memory_type else _DEFAULT_READ_TYPES
        scope_map = self._scope("user", user_id)
        rows: list[dict[str, Any]] = []

        try:
            body: dict[str, Any] = {
                "scope": scope_map,
                "simpleRetrievalParams": {"pageSize": min(max(limit, 1), 100)},
            }
            if query:
                body = {
                    "scope": scope_map,
                    "similaritySearchParams": {
                        "searchQuery": query,
                        "topK": min(max(limit, 1), 100),
                    },
                }
            resp = self._client.post(
                f"{self._base}/{self.parent}/memories:retrieve",
                headers=self._headers(),
                json=body,
            )
            if resp.status_code >= 400:
                raise MemoryBankError(f"retrieve {resp.status_code}: {resp.text[:400]}")
            for item in resp.json().get("retrievedMemories") or []:
                mem = item.get("memory") or {}
                parsed = self._parse_fact(mem.get("fact") or "")
                rows.append(
                    {
                        "id": (mem.get("name") or "").split("/")[-1],
                        "name": mem.get("name"),
                        "ts": time.time(),
                        "scope": "user",
                        "type": parsed["type"],
                        "key": parsed["key"],
                        "value": parsed["value"],
                        "user_id": user_id,
                        "app_id": self.settings.app_id,
                        "remote_persisted": True,
                        "fact": mem.get("fact"),
                    }
                )
        except Exception:
            # fall through to write-through cache
            pass

        cache_key = "|".join(f"{k}={v}" for k, v in sorted(scope_map.items()))
        with _LOCK:
            cached = list(_WRITE_CACHE.get(cache_key) or [])

        merged = {r.get("id") or r.get("value"): r for r in cached + rows}
        out = list(merged.values())

        def ok(r: dict[str, Any]) -> bool:
            if key and r.get("key") != key:
                return False
            if memory_type and r.get("type") != memory_type:
                return False
            if r.get("type") not in types and memory_type is None and key is None:
                # still allow typed rows from remote that match taxonomy
                pass
            return True

        out = [r for r in out if ok(r)]
        out.sort(key=lambda r: float(r.get("ts") or 0), reverse=True)
        return out[:limit]

    @staticmethod
    def _parse_fact(fact: str) -> dict[str, str]:
        # "[type|key] value"
        if fact.startswith("[") and "]" in fact:
            head, _, rest = fact.partition("]")
            head = head.lstrip("[")
            if "|" in head:
                mtype, mkey = head.split("|", 1)
                return {"type": mtype.strip(), "key": mkey.strip(), "value": rest.strip()}
        return {"type": "factual", "key": "fact", "value": fact}
