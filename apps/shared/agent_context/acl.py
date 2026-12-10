from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Principal:
    user_id: str
    username: str
    roles: list[str]
    token: str | None = None
    obo_token: str | None = None


def load_acl(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _role_hit(allowed_roles: list[str], roles: list[str]) -> bool:
    return bool(set(allowed_roles or []) & set(roles or []))


def _user_hit(allowed_user_ids: list[str], user_id: str) -> bool:
    return user_id in (allowed_user_ids or [])


def kb_allowed(entry: dict[str, Any], principal: Principal) -> bool:
    roles_ok = _role_hit(entry.get("allowed_roles") or [], principal.roles)
    user_ok = _user_hit(entry.get("allowed_user_ids") or [], principal.user_id)
    mode = (entry.get("grant_mode") or "union").lower()
    allowed_roles = entry.get("allowed_roles") or []
    allowed_users = entry.get("allowed_user_ids") or []

    # User-only KB (no roles): require user hit
    if not allowed_roles and allowed_users:
        return user_ok
    # Role-only KB (no users): require role hit
    if allowed_roles and not allowed_users:
        return roles_ok
    if mode == "intersection":
        return roles_ok and user_ok
    return roles_ok or user_ok


def policy_allowed(entry: dict[str, Any], principal: Principal) -> bool:
    return _role_hit(entry.get("allowed_roles") or [], principal.roles)


def role_resource_allowed(entry: dict[str, Any], principal: Principal) -> bool:
    return _role_hit(entry.get("allowed_roles") or [], principal.roles)


def accessible_kbs(acl: dict[str, Any], principal: Principal) -> list[dict[str, Any]]:
    return [e for e in acl.get("knowledge_bases", []) if kb_allowed(e, principal)]


def accessible_policies(acl: dict[str, Any], principal: Principal) -> list[dict[str, Any]]:
    return [e for e in acl.get("policy_docs", []) if policy_allowed(e, principal)]


def accessible_skills(acl: dict[str, Any], principal: Principal) -> list[dict[str, Any]]:
    return [e for e in acl.get("skills", []) if role_resource_allowed(e, principal)]


def accessible_agents(acl: dict[str, Any], principal: Principal) -> list[dict[str, Any]]:
    return [e for e in acl.get("agents", []) if role_resource_allowed(e, principal)]


def accessible_mcp(acl: dict[str, Any], principal: Principal) -> list[dict[str, Any]]:
    return [e for e in acl.get("mcp_tools", []) if role_resource_allowed(e, principal)]


def _annotate(
    entries: list[dict[str, Any]],
    principal: Principal,
    allowed_fn,
    *,
    fields: tuple[str, ...] = ("id", "title", "description"),
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in entries or []:
        row = {k: entry.get(k) for k in fields if entry.get(k) is not None}
        if "id" not in row:
            continue
        row["allowed"] = bool(allowed_fn(entry, principal))
        out.append(row)
    return out


def annotated_access_catalog(acl: dict[str, Any], principal: Principal) -> dict[str, list[dict[str, Any]]]:
    """Full ACL catalogs with an `allowed` flag for the current principal."""
    return {
        "knowledge_bases": _annotate(acl.get("knowledge_bases") or [], principal, kb_allowed),
        "policies": _annotate(acl.get("policy_docs") or [], principal, policy_allowed),
        "skills": _annotate(acl.get("skills") or [], principal, role_resource_allowed, fields=("id", "description")),
        "agents": _annotate(acl.get("agents") or [], principal, role_resource_allowed, fields=("id", "description")),
        "mcp_tools": _annotate(acl.get("mcp_tools") or [], principal, role_resource_allowed, fields=("id", "description")),
    }
