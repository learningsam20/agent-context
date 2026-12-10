# Ping ↔ Keycloak federation

**Status:** Required for production-shaped identity; local demo uses Keycloak (or local JWT) with the same role/user claims.

## Target design

1. PingFederate (or PingOne) is the enterprise IdP.
2. Keycloak brokers Ping via SAML or OIDC.
3. Realm roles `Engineer` / `Manager` are mapped from Ping groups/attributes.
4. `sub` / user id attributes map to `engineer-001` / `manager-001` (or directory UUIDs).
5. Agent API performs OAuth 2.0 token exchange (OBO) against Keycloak for `sample-apis` and search audiences.

## Local without Ping

Set `PING_FEDERATION_ENABLED=false`. Use `/auth/login` with:

| User | Password | user_id | Role |
| --- | --- | --- | --- |
| engineer | engineer-pass | engineer-001 | Engineer |
| manager | manager-pass | manager-001 | Manager |

Optional Keycloak: `docker compose -f common/docker/docker-compose.keycloak.yml up -d`
