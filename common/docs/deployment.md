# Deployment architecture — common

Local: `common/scripts/start.sh`
Cloud: Terraform + Helm under `common/` (scaffold). Secrets from native vault; config from .env / ConfigMap.
