# Run the same app on Azure

One UI/API process set (`:5776` / `:5787`). Azure backends come from **Terraform + Helm**, not hand-edited vault/search URLs in `.env`.

## What you set vs what is provisioned

| You set (`.env`) | Terraform / Helm inject |
| --- | --- |
| `CLOUD_TARGET=azure` | — |
| `AZURE_TENANT_ID` (optional if `az login`) | resolved tenant in outputs |
| `AZURE_SUBSCRIPTION_ID` (optional) | subscription from CLI |
| App ports, OpenRouter model ids, Keycloak | — |
| — | `AZURE_KEY_VAULT_URL` |
| — | `AZURE_SEARCH_ENDPOINT` |
| — | `AZURE_SEARCH_API_KEY` (also stored in Key Vault) |
| — | `AZURE_SEARCH_INDEX` |

Generated file (gitignored): `azure/.generated/env`  
Helm overlay: `azure/.generated/helm-values.yaml`

## Steps

```bash
# 1) Login
az login
az account set --subscription <id>   # optional

# 2) Put tenant in .env if you want it fixed
# AZURE_TENANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx

# 3) Provision RG + Key Vault + AI Search (free SKU default)
./azure/scripts/provision.sh

# 4) Run the same app with injected Azure config
./azure/scripts/start.sh
```

Check: `curl -s http://localhost:5787/health | jq .cloud`

## Helm

```bash
helm upgrade --install agent-context ./azure/helm \
  -f ./azure/helm/values.yaml \
  -f ./azure/.generated/helm-values.yaml
```

ConfigMap gets non-secret Azure endpoints; search/OpenRouter keys come from Key Vault via SecretProviderClass.

## Foundry Memory region

Memory stores are **not available in `eastus`**. Use a supported region (e.g. **`eastus2`**).  
Docs: [Memory region availability](https://learn.microsoft.com/azure/foundry/agents/concepts/what-is-memory#region-availability).

```bash
# Creates AIServices + project in eastus2, model deploys, AccountManagedIdentity
# OpenAI connection, and memory store. Search/KV can stay where they are.
FOUNDRY_LOCATION=eastus2 ./azure/scripts/setup-foundry-project.sh
./azure/scripts/start.sh
```

In the Foundry portal, open account **`aifagentctxeus2`** / project **`agentctx`** (East US 2) — not the older `aifagentctxgj45` East US project.

## Without provisioning yet

`./azure/scripts/start.sh` still runs in **azure-dev-fallback** (file index) and warns that `.generated/env` is missing.
