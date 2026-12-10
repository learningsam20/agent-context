# Deployment architecture — azure

Local: `common/scripts/start.sh`
Cloud: Terraform + Helm under `azure/` (scaffold). Secrets from native vault; config from .env / ConfigMap.
