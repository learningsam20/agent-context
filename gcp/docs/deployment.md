# Deployment — GCP

## Local process (demo)

```bash
./gcp/scripts/provision.sh   # Secret Manager · GCS · Firestore · Memory Bank · seed
./gcp/scripts/start.sh       # CLOUD_TARGET=gcp, requires gcp/.generated/env
```

Ports (shared across clouds): UI `:5776`, Agent API `:5787`, Sample APIs `:5786`, Keycloak `:5788`.

Generated config: `gcp/.generated/env` (gitignored).

## Terraform

| Resource | Purpose |
| --- | --- |
| `google_secret_manager_secret` | OpenRouter API key |
| `google_storage_bucket` | Knowledge corpus / seed mirror |
| `google_firestore_database` | Native mode DB for interim vectors |
| Project services | aiplatform, secretmanager, firestore, storage, iam |

Memory Bank (Reasoning Engine) is created by `setup-memory-bank.sh` (API), not Terraform — same pattern as AWS AgentCore Memory.

## Helm / GKE

Scaffold chart under `gcp/helm`. Values snippet written to `gcp/.generated/helm-values.yaml` by provision. Cloud deploy is optional for local demos.

## Destroy

```bash
./gcp/scripts/destroy.sh
```

Deletes Reasoning Engine (best-effort), empties GCS, wipes Firestore collection, then `terraform destroy`. Restores `CLOUD_TARGET=local` in `.env` if it was `gcp`.
