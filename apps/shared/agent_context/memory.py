from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from agent_context.settings import Settings

MemoryType = Literal["long-term", "short-term", "episodic", "factual", "procedural"]
Scope = Literal["app", "user"]


class MemoryStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.memory_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, scope: Scope, app_id: str, user_id: str | None) -> Path:
        if scope == "app":
            p = self.root / "app" / app_id
        else:
            p = self.root / "user" / (user_id or "unknown") / app_id
        p.mkdir(parents=True, exist_ok=True)
        return p / "memories.jsonl"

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
        app = app_id or self.settings.app_id
        record = {
            "id": str(uuid.uuid4()),
            "ts": time.time(),
            "scope": scope,
            "type": memory_type,
            "key": key,
            "value": value,
            "user_id": user_id,
            "app_id": app,
        }
        path = self._path(scope, app, user_id)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        if memory_type == "short-term" and scope == "user":
            self._trim_short_term(path)
        return record

    def _trim_short_term(self, path: Path) -> None:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        short = [r for r in rows if r.get("type") == "short-term"]
        other = [r for r in rows if r.get("type") != "short-term"]
        short = short[-self.settings.short_term_max_messages :]
        with path.open("w", encoding="utf-8") as f:
            for r in other + short:
                f.write(json.dumps(r) + "\n")

    def read(
        self,
        *,
        user_id: str,
        key: str | None = None,
        memory_type: MemoryType | None = None,
        app_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """User-scoped wins over app-scoped on same key."""
        app = app_id or self.settings.app_id
        user_rows = self._load(self._path("user", app, user_id))
        app_rows = self._load(self._path("app", app, None))

        def filt(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out = rows
            if key:
                out = [r for r in out if r.get("key") == key]
            if memory_type:
                out = [r for r in out if r.get("type") == memory_type]
            return out

        user_f = filt(user_rows)
        app_f = filt(app_rows)
        if key:
            if user_f:
                return user_f[-limit:]
            return app_f[-limit:]
        # merge: user first, then app keys not present in user
        user_keys = {r["key"] for r in user_f}
        merged = user_f + [r for r in app_f if r["key"] not in user_keys]
        return merged[-limit:]

    def _load(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
