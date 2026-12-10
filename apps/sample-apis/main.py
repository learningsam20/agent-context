"""Role-based sample APIs for OBO/RBAC demos."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from agent_context.acl import Principal, load_acl, role_resource_allowed
from agent_context.auth import AuthError, decode_user_token, exchange_obo
from agent_context.settings import get_settings

settings = get_settings()
app = FastAPI(title="Agent Context Sample APIs", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_obo_principal(authorization: str | None = Header(default=None)) -> Principal:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization")
    try:
        return decode_user_token(settings, authorization)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def require_roles(*roles: str):
    def dep(principal: Principal = Depends(require_obo_principal)) -> Principal:
        if not set(roles) & set(principal.roles):
            raise HTTPException(
                status_code=403,
                detail=f"Not permitted for your role. Required one of: {list(roles)}",
            )
        return principal

    return dep


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "sample-apis"}


@app.get("/api/v1/deployments")
def deployments(principal: Principal = Depends(require_roles("Engineer"))) -> dict[str, Any]:
    return {
        "caller": {"user_id": principal.user_id, "roles": principal.roles},
        "items": [
            {"id": "deploy-241", "service": "checkout", "status": "healthy", "version": "1.18.2"},
            {"id": "deploy-242", "service": "search-ingest", "status": "canary", "version": "0.9.1"},
        ],
    }


@app.get("/api/v1/budgets")
def budgets(principal: Principal = Depends(require_roles("Manager"))) -> dict[str, Any]:
    return {
        "caller": {"user_id": principal.user_id, "roles": principal.roles},
        "quarter": "Q1",
        "items": [
            {"vendor": "Observability SaaS", "amount": 4200, "status": "approved"},
            {"vendor": "Support outsourcing", "amount": 18000, "status": "needs_vp"},
        ],
    }


@app.get("/api/v1/incidents")
def incidents(principal: Principal = Depends(require_roles("Engineer", "Manager"))) -> dict[str, Any]:
    return {
        "caller": {"user_id": principal.user_id, "roles": principal.roles},
        "items": [
            {"id": "INC-100", "sev": 2, "title": "Checkout latency", "status": "mitigated"},
            {"id": "INC-101", "sev": 3, "title": "Search relevance dip", "status": "open"},
        ],
    }


@app.get("/api/v1/access-matrix")
def access_matrix(principal: Principal = Depends(require_obo_principal)) -> dict[str, Any]:
    acl = load_acl(settings.acl_path)
    apis = []
    for entry in acl.get("sample_apis", []):
        apis.append(
            {
                "id": entry["id"],
                "path": entry["path"],
                "allowed_roles": entry["allowed_roles"],
                "allowed_now": role_resource_allowed(entry, principal),
            }
        )
    return {"user_id": principal.user_id, "roles": principal.roles, "sample_apis": apis}


@app.post("/api/v1/obo-echo")
def obo_echo(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Helper: exchange user token → OBO and echo principal."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization")
    obo = exchange_obo(settings, authorization)
    principal = decode_user_token(settings, obo)
    return {
        "obo_token_prefix": obo[:24] + "...",
        "user_id": principal.user_id,
        "roles": principal.roles,
    }
