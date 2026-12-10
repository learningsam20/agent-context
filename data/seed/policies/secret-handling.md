# Secret & Credential Handling

**Policy ID:** pol-secret-handling  
**Allowed roles:** Engineer  
**Classification:** Engineering

## Rules

1. Secrets live in cloud-native vaults only (Key Vault / Secret Manager / Secrets Manager).
2. `.env` may hold non-secret config; never commit API keys or client secrets.
3. Rotate demo Keycloak client secrets every 90 days.
4. OBO tokens must not be logged. Redact `Authorization` headers in traces.

## Engineer checklist

- [ ] No secrets in git
- [ ] Vault references in deploy manifests
- [ ] Local inject via sealed env file excluded from VCS
