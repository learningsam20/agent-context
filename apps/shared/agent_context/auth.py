from __future__ import annotations

import time
from typing import Any

import httpx
import jwt

from agent_context.acl import Principal
from agent_context.settings import Settings


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


DEMO_USERS = {
    "engineer": {
        "user_id": "engineer-001",
        "username": "engineer",
        "roles": ["Engineer"],
        "password": "engineer-pass",
    },
    "manager": {
        "user_id": "manager-001",
        "username": "manager",
        "roles": ["Manager"],
        "password": "manager-pass",
    },
}


def issue_local_token(settings: Settings, username: str, password: str) -> dict[str, Any]:
    user = DEMO_USERS.get(username)
    if not user or user["password"] != password:
        raise AuthError("Invalid credentials", 401)
    now = int(time.time())
    payload = {
        "sub": user["user_id"],
        "preferred_username": user["username"],
        "realm_access": {"roles": user["roles"]},
        "aud": settings.keycloak_client_id,
        "iss": f"{settings.keycloak_url}/realms/{settings.keycloak_realm}",
        "iat": now,
        "exp": now + 3600,
        "typ": "Bearer",
    }
    token = jwt.encode(payload, settings.local_auth_hmac_secret, algorithm="HS256")
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": 3600,
        "user_id": user["user_id"],
        "username": user["username"],
        "roles": user["roles"],
    }


def _roles_from_claims(claims: dict[str, Any]) -> list[str]:
    roles: list[str] = []
    realm = claims.get("realm_access") or {}
    roles.extend(realm.get("roles") or [])
    for r in claims.get("roles") or []:
        roles.append(r)
    # normalize known app roles
    out = []
    for r in roles:
        if r in ("Engineer", "Manager") and r not in out:
            out.append(r)
    return out


def decode_user_token(settings: Settings, token: str) -> Principal:
    if not token:
        raise AuthError("Missing token", 401)
    raw = token.removeprefix("Bearer ").strip()
    claims: dict[str, Any] | None = None

    if settings.allow_local_jwt:
        try:
            claims = jwt.decode(
                raw,
                settings.local_auth_hmac_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
        except jwt.PyJWTError:
            claims = None

    if claims is None:
        # Best-effort Keycloak JWKS validation; fall back to unverified decode for local demos
        try:
            jwks_url = (
                f"{settings.keycloak_url}/realms/{settings.keycloak_realm}"
                "/protocol/openid-connect/certs"
            )
            with httpx.Client(timeout=5.0) as client:
                jwks = client.get(jwks_url).json()
            header = jwt.get_unverified_header(raw)
            key = next((k for k in jwks.get("keys", []) if k.get("kid") == header.get("kid")), None)
            if key:
                from jwt.algorithms import RSAAlgorithm

                public = RSAAlgorithm.from_jwk(key)
                claims = jwt.decode(
                    raw,
                    public,
                    algorithms=[header.get("alg", "RS256")],
                    options={"verify_aud": False},
                )
        except Exception:
            try:
                claims = jwt.decode(raw, options={"verify_signature": False})
            except jwt.PyJWTError as exc:
                raise AuthError("Invalid token", 401) from exc

    if not claims:
        raise AuthError("Invalid token", 401)

    user_id = str(claims.get("sub") or "")
    username = str(claims.get("preferred_username") or claims.get("username") or user_id)
    roles = _roles_from_claims(claims)
    if not user_id or not roles:
        raise AuthError("Token missing user or roles", 401)
    return Principal(user_id=user_id, username=username, roles=roles, token=raw)


def exchange_obo(settings: Settings, user_token: str, audience: str | None = None) -> str:
    """OBO / token exchange against Keycloak. Falls back to stamped local OBO JWT."""
    aud = audience or settings.obo_audience
    raw = user_token.removeprefix("Bearer ").strip()
    token_url = (
        f"{settings.keycloak_url}/realms/{settings.keycloak_realm}"
        "/protocol/openid-connect/token"
    )
    data = {
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "client_id": settings.keycloak_client_id,
        "client_secret": settings.keycloak_client_secret,
        "subject_token": raw,
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "audience": aud,
    }
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(token_url, data=data)
            if resp.status_code == 200:
                return resp.json()["access_token"]
    except Exception:
        pass

    if not settings.allow_local_jwt:
        raise AuthError("OBO exchange failed", 403)

    # Local OBO stamp: preserves subject + roles, marks act/obo audience
    try:
        claims = jwt.decode(raw, settings.local_auth_hmac_secret, algorithms=["HS256"], options={"verify_aud": False})
    except jwt.PyJWTError:
        claims = jwt.decode(raw, options={"verify_signature": False})
    now = int(time.time())
    obo_claims = {
        "sub": claims.get("sub"),
        "preferred_username": claims.get("preferred_username"),
        "realm_access": claims.get("realm_access"),
        "roles": _roles_from_claims(claims),
        "aud": aud,
        "act": {"sub": settings.keycloak_client_id},
        "obo": True,
        "iat": now,
        "exp": now + 1800,
        "iss": f"{settings.keycloak_url}/realms/{settings.keycloak_realm}",
    }
    return jwt.encode(obo_claims, settings.local_auth_hmac_secret, algorithm="HS256")
