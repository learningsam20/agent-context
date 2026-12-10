"""LangSmith-only tracing for chat turns (cloud; no local Docker)."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator
from urllib.parse import quote

from agent_context.settings import Settings

_client: Any = None
_settings: Settings | None = None

# SmithDB queries default to the last 24h when min_start_time is omitted.
_LOOKBACK = timedelta(days=90)
_RUN_SELECTS = [
    "ID",
    "NAME",
    "RUN_TYPE",
    "START_TIME",
    "END_TIME",
    "INPUTS",
    "OUTPUTS",
    "METADATA",
    "EXTRA",
    "TAGS",
    "TRACE_ID",
]


def configure(settings: Settings) -> None:
    global _client, _settings
    _settings = settings
    _client = None
    if not settings.langsmith_api_key:
        os.environ.pop("LANGSMITH_TRACING", None)
        os.environ.pop("LANGCHAIN_TRACING_V2", None)
        return
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project or "agent-context"
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project or "agent-context"
    endpoint = (settings.langsmith_endpoint or "https://api.smith.langchain.com").rstrip("/")
    os.environ["LANGSMITH_ENDPOINT"] = endpoint
    os.environ["LANGCHAIN_ENDPOINT"] = endpoint
    try:
        from langsmith import Client

        _client = Client(api_key=settings.langsmith_api_key, api_url=endpoint)
    except Exception:
        _client = None


def enabled() -> bool:
    return _client is not None


def flush() -> None:
    # LangSmith SDK posts asynchronously; wait briefly for pending runs.
    if _client is None:
        return
    try:
        from langsmith import wait_for_all_tracers

        wait_for_all_tracers()
    except Exception:
        pass


class _Noop:
    def __enter__(self) -> "_Noop":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def end(self, **kwargs: Any) -> None:
        return None

    def add_outputs(self, outputs: dict[str, Any]) -> None:
        return None


@contextmanager
def observation(
    *,
    name: str,
    as_type: str = "span",
    session_id: str | None = None,
    user_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    input: Any = None,
    model: str | None = None,
) -> Iterator[Any]:
    """Yield a LangSmith run context, or a no-op when LangSmith is unset."""
    if _client is None or _settings is None or not _settings.langsmith_api_key:
        stub = _Noop()
        yield stub
        return

    run_type = {
        "span": "chain",
        "generation": "llm",
        "tool": "tool",
        "retriever": "retriever",
        "chain": "chain",
        "llm": "llm",
        "guardrail": "chain",
        "auth": "tool",
        "memory": "tool",
        "retrieve": "retriever",
    }.get(as_type, "chain")

    meta = dict(metadata or {})
    if session_id:
        meta["thread_id"] = session_id
        meta["session_id"] = session_id
    if user_id:
        meta["user_id"] = user_id
    if model:
        meta["model"] = model

    tags = ["agent-context"]
    if session_id:
        tags.append(session_id)

    try:
        from langsmith import trace as ls_trace
    except Exception:
        stub = _Noop()
        yield stub
        return

    # Do not catch exceptions raised by the caller's body after yield — that
    # causes "generator didn't stop after throw()" under @contextmanager.
    try:
        cm = ls_trace(
            name=name,
            run_type=run_type,
            inputs=input if isinstance(input, dict) else {"input": input},
            metadata=meta,
            tags=tags,
            project_name=_settings.langsmith_project or "agent-context",
        )
        run = cm.__enter__()
    except Exception:
        stub = _Noop()
        yield stub
        return

    wrapper = _RunWrapper(run)
    try:
        yield wrapper
    except Exception:
        try:
            cm.__exit__(*sys.exc_info())
        except Exception:
            pass
        raise
    else:
        if wrapper._outputs is not None:
            try:
                run.end(outputs=wrapper._outputs)
            except Exception:
                pass
        try:
            cm.__exit__(None, None, None)
        except Exception:
            pass


class _RunWrapper:
    def __init__(self, run: Any):
        self._run = run
        self._outputs: dict[str, Any] | None = None

    def update(self, **kwargs: Any) -> None:
        outputs = kwargs.get("output")
        if outputs is not None:
            if not isinstance(outputs, dict):
                outputs = {"output": outputs}
            self._outputs = outputs
            try:
                self._run.end(outputs=outputs)
            except Exception:
                pass
        # LangSmith has no update_trace equivalent; stash on metadata if present
        if "level" in kwargs or "status_message" in kwargs:
            err = kwargs.get("status_message") or kwargs.get("error")
            if err:
                self._outputs = {**(self._outputs or {}), "error": err}

    def update_trace(self, **kwargs: Any) -> None:
        # Best-effort: fold into outputs / ignore if unsupported
        out = {}
        if "input" in kwargs:
            out["trace_input"] = kwargs["input"]
        if kwargs.get("metadata"):
            out["trace_metadata"] = kwargs["metadata"]
        if out:
            self._outputs = {**(self._outputs or {}), **out}

    def end(self, **kwargs: Any) -> None:
        self.update(**kwargs)


def _min_start_time() -> datetime:
    return datetime.now(timezone.utc) - _LOOKBACK


def _run_metadata(run: Any) -> dict[str, Any]:
    md = getattr(run, "metadata", None)
    if isinstance(md, dict) and md:
        return md
    extra = getattr(run, "extra", None) or {}
    if isinstance(extra, dict):
        nested = extra.get("metadata") or {}
        if isinstance(nested, dict):
            return nested
    return {}


def _session_id_from_run(run: Any) -> str | None:
    md = _run_metadata(run)
    sid = md.get("thread_id") or md.get("session_id")
    if sid:
        return str(sid)
    for tag in getattr(run, "tags", None) or []:
        if tag and tag != "agent-context":
            return str(tag)
    session_name = getattr(run, "session_name", None)
    if session_name:
        return str(session_name)
    run_id = getattr(run, "id", None)
    return str(run_id) if run_id else None


async def _resolve_project_id(project_name: str) -> str:
    project = await _client.aread_project(project_name=project_name)
    return str(project.id)


async def list_sessions(settings: Settings, *, limit: int = 50) -> list[dict[str, Any]]:
    if not settings.langsmith_api_key:
        return []
    configure(settings)
    if _client is None:
        return []
    project_name = settings.langsmith_project or "agent-context"
    try:
        project_id = await _resolve_project_id(project_name)
        page_size = min(max(limit * 3, 1), 100)
        runs: list[Any] = []
        async for trace in _client.traces.query(
            project_id=project_id,
            min_start_time=_min_start_time(),
            page_size=page_size,
            selects=_RUN_SELECTS,
        ):
            root = getattr(trace, "root_run", None)
            if root is not None:
                runs.append(root)
            if len(runs) >= page_size:
                break
    except Exception:
        return []

    by_session: dict[str, dict[str, Any]] = {}
    for run in runs:
        sid = _session_id_from_run(run)
        if not sid:
            continue
        md = _run_metadata(run)
        start = getattr(run, "start_time", None)
        prev = by_session.get(sid)
        if prev is None or (start and str(start) > str(prev.get("updatedAt") or "")):
            by_session[sid] = {
                "id": sid,
                "sessionId": sid,
                "createdAt": str(getattr(run, "start_time", "") or ""),
                "updatedAt": str(start or ""),
                "userId": md.get("user_id"),
                "name": getattr(run, "name", None) or "chat",
            }
    ordered = sorted(by_session.values(), key=lambda s: s.get("updatedAt") or "", reverse=True)
    return ordered[:limit]


async def get_session_traces(settings: Settings, session_id: str, *, limit: int = 50) -> dict[str, Any]:
    if not settings.langsmith_api_key:
        return {"session_id": session_id, "traces": [], "error": "LANGSMITH_API_KEY not configured"}
    configure(settings)
    if _client is None:
        return {"session_id": session_id, "traces": [], "error": "LangSmith client unavailable"}
    project_name = settings.langsmith_project or "agent-context"
    host = (settings.langsmith_app_url or "https://smith.langchain.com").rstrip("/")
    try:
        project_id = await _resolve_project_id(project_name)
        min_start = _min_start_time()
        # Prefer tag filter (we tag each run with thread_id)
        runs: list[Any] = []
        async for run in _client.runs.query(
            project_ids=[project_id],
            is_root=True,
            filter=f'has(tags, "{session_id}")',
            min_start_time=min_start,
            page_size=min(max(limit, 1), 1000),
            selects=_RUN_SELECTS,
        ):
            runs.append(run)
            if len(runs) >= limit:
                break
        if not runs:
            # Fallback: scan recent roots for metadata match
            recent: list[Any] = []
            async for trace in _client.traces.query(
                project_id=project_id,
                min_start_time=min_start,
                page_size=100,
                selects=_RUN_SELECTS,
            ):
                root = getattr(trace, "root_run", None)
                if root is not None:
                    recent.append(root)
                if len(recent) >= 100:
                    break
            for run in recent:
                md = _run_metadata(run)
                if md.get("thread_id") == session_id or md.get("session_id") == session_id:
                    runs.append(run)
    except Exception as exc:
        return {"session_id": session_id, "traces": [], "error": str(exc)}

    traces: list[dict[str, Any]] = []
    for run in runs[:limit]:
        trace_id = getattr(run, "trace_id", None) or getattr(run, "id", None)
        observations: list[dict[str, Any]] = []
        try:
            children_resp = await _client.traces.list_runs(
                str(trace_id),
                project_id=project_id,
                selects=_RUN_SELECTS,
            )
            children = list(getattr(children_resp, "items", None) or [])
            for child in children:
                observations.append(
                    {
                        "id": str(getattr(child, "id", "") or ""),
                        "name": getattr(child, "name", "") or "",
                        "type": getattr(child, "run_type", None) or "chain",
                        "startTime": str(getattr(child, "start_time", "") or ""),
                        "endTime": str(getattr(child, "end_time", "") or ""),
                        "input": getattr(child, "inputs", None),
                        "output": getattr(child, "outputs", None),
                        "metadata": _run_metadata(child),
                        "model": (getattr(child, "extra", None) or {}).get("metadata", {}).get("model")
                        if isinstance(getattr(child, "extra", None), dict)
                        else None,
                    }
                )
        except Exception:
            observations = []

        latency = None
        try:
            if getattr(run, "end_time", None) and getattr(run, "start_time", None):
                latency = (run.end_time - run.start_time).total_seconds()
        except Exception:
            pass

        traces.append(
            {
                "id": str(getattr(run, "id", "") or ""),
                "name": getattr(run, "name", None) or "chat",
                "timestamp": str(getattr(run, "start_time", "") or ""),
                "input": getattr(run, "inputs", None),
                "output": getattr(run, "outputs", None),
                "metadata": _run_metadata(run),
                "observations": observations,
                "latency": latency,
                "url": f"{host}/o/default/projects/p/{quote(project_name)}/r/{quote(str(getattr(run, 'id', '') or ''))}",
            }
        )

    return {
        "session_id": session_id,
        "traces": traces,
        "langsmith_url": f"{host}/o/default/projects/p/{quote(project_name)}",
    }
