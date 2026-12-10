"""Agent API — OBO, RAG, memory, guardrails, CopilotKit-compatible chat."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent_context.acl import annotated_access_catalog, load_acl
from agent_context.auth import AuthError, decode_user_token, exchange_obo, issue_local_token
from agent_context.cloud import get_provider
from agent_context.index import build_index
from agent_context.settings import get_settings
from agent_context import tracing as lf
from graph import run_agent


def _auth(authorization: str | None):
    try:
        return decode_user_token(settings, authorization or "")
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

settings = get_settings()
lf.configure(settings)
app = FastAPI(title="Agent Context Agent API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple pause flag for lifecycle pause/resume
PAUSED = False


class LoginRequest(BaseModel):
    username: str
    password: str


class ChatRequest(BaseModel):
    message: str
    thread_id: str | None = None


class MemoryWriteRequest(BaseModel):
    scope: str = Field(pattern="^(app|user)$")
    memory_type: str
    key: str
    value: str


@app.get("/health")
def health() -> dict[str, Any]:
    provider = get_provider(settings)
    return {
        "status": "ok" if not PAUSED else "paused",
        "service": "agent-api",
        "paused": PAUSED,
        "cloud_target": settings.cloud_target,
        "cloud": provider.info(),
    }


@app.post("/admin/pause")
def pause() -> dict[str, bool]:
    global PAUSED
    PAUSED = True
    return {"paused": True}


@app.post("/admin/resume")
def resume() -> dict[str, bool]:
    global PAUSED
    PAUSED = False
    return {"paused": False}


@app.post("/auth/login")
def login(body: LoginRequest) -> dict[str, Any]:
    """Native login against Keycloak when available; local JWT demo users otherwise."""
    try:
        return issue_local_token(settings, body.username, body.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.get("/auth/me")
def me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    principal = _auth(authorization)
    return {
        "user_id": principal.user_id,
        "username": principal.username,
        "roles": principal.roles,
    }


@app.post("/auth/obo")
def obo(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing token")
    try:
        token = exchange_obo(settings, authorization)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"obo_token": token, "audience": settings.obo_audience}


@app.get("/access/snapshot")
def access_snapshot(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    principal = _auth(authorization)
    acl = load_acl(settings.acl_path)
    catalog = annotated_access_catalog(acl, principal)
    return {
        "user_id": principal.user_id,
        "roles": principal.roles,
        **catalog,
    }


@app.post("/index/rebuild")
def index_rebuild() -> dict[str, Any]:
    chunks = build_index(settings, redact_ingest=settings.pii_redact_ingest)
    return {"chunk_count": len(chunks)}


@app.post("/memory")
def memory_write(
    body: MemoryWriteRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    principal = _auth(authorization)
    store = get_provider(settings).memory()
    return store.write(
        scope=body.scope,  # type: ignore[arg-type]
        memory_type=body.memory_type,  # type: ignore[arg-type]
        key=body.key,
        value=body.value,
        user_id=principal.user_id if body.scope == "user" else None,
    )


@app.get("/memory")
def memory_read(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    principal = _auth(authorization)
    store = get_provider(settings).memory()
    return {"items": store.read(user_id=principal.user_id)}


@app.get("/sessions")
async def list_sessions(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _auth(authorization)
    sessions = await lf.list_sessions(settings, limit=50)
    return {
        "sessions": sessions,
        "langsmith_url": settings.langsmith_app_url,
        "project": settings.langsmith_project,
        "enabled": bool(settings.langsmith_api_key),
    }


@app.get("/sessions/{session_id}")
async def session_detail(session_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _auth(authorization)
    return await lf.get_session_traces(settings, session_id, limit=50)


@app.post("/chat")
def chat(body: ChatRequest, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if PAUSED:
        raise HTTPException(status_code=503, detail="Agent paused")
    principal = _auth(authorization)
    result = run_agent(settings, principal, body.message, thread_id=body.thread_id)
    if body.thread_id and not result.get("thread_id"):
        result["thread_id"] = body.thread_id
    return result


# CopilotKit-friendly alias
@app.post("/copilotkit/chat")
def copilotkit_chat(
    body: ChatRequest, authorization: str | None = Header(default=None)
) -> dict[str, Any]:
    return chat(body, authorization)
