# GCP stack — landing

Independent GCP deployment of Agent Context (`CLOUD_TARGET=gcp`), mirrored to the Azure Foundry stack using **Agent Search** (knowledge) and **Vertex AI Agent Engine Memory Bank** (memory).

## Capability map (Azure ↔ GCP)

| Capability | Azure | GCP (this stack) |
| --- | --- | --- |
| Vault | Key Vault | **Secret Manager** |
| Knowledge / RAG | AI Search + Foundry IQ KB | **Agent Search** (formerly Vertex AI Search; Discovery Engine API) |
| Memory | Foundry Agent Memory (eastus2) | **Vertex AI Agent Engine Memory Bank** |
| Object store | — | **GCS** knowledge bucket (seed for Agent Search ingest) |
| Observability | LangSmith | LangSmith (same app tracing) |
| Deploy | Terraform + Helm under `azure/` | Terraform + Helm under `gcp/` |

### Product naming note

**Agent Search** = renamed Vertex AI Search / AI Applications / Agent Builder. Console may still say “Vertex AI Search”; APIs use `discoveryengine.googleapis.com`.

Optional interim (not default): `GCP_KNOWLEDGE_BACKEND=firestore-openrouter` with seed embed presets.

## Docs

| Doc | Link |
| --- | --- |
| Architecture | [`architecture.md`](architecture.md) · [`assets/gcp/diagrams/architecture.mmd`](../../assets/gcp/diagrams/architecture.mmd) |
| Data flow | [`data-flow.md`](data-flow.md) · [`assets/gcp/diagrams/data-flow.mmd`](../../assets/gcp/diagrams/data-flow.mmd) |
| Deployment | [`deployment.md`](deployment.md) |
| BOM | [`common/docs/bom.md`](../../common/docs/bom.md) |

## Steps

```bash
gcloud auth application-default login
gcloud config set project YOUR_PROJECT
./gcp/scripts/provision.sh   # Terraform + Memory Bank + Agent Search seed
./gcp/scripts/start.sh
```

Check: `curl -s http://localhost:5787/health | jq .cloud`  
Expected: `mode: gcp-agent-engine`, `search: agent-search`, `memory: vertex-memory-bank`.

## ACL variance (same matrix as Azure / AWS)

| Resource | Engineer | Manager |
| --- | --- | --- |
| Engineering Runbooks | ● allowed | ● allowed (oversight grant) |
| Engineer Personal Onboarding Notes | ● user-id only | ○ denied |
| Manager Finance Pack | ○ denied | ● role ∩ user_id |
| HR Compensation Guidelines | ○ denied | ● role |
| Shared Product FAQ | ● both roles | ● both roles |
| Engineering On-Call Policy | ● allowed | ○ denied |
| Quarterly Budget / Hiring policies | ○ denied | ● allowed |
| Eng tools / deployments API | ● | ○ |
| Finance tools / budgets API | ○ | ● |

## Demo assets (ordered walkthrough)

Media lives in [`assets/gcp/demo/`](../../assets/gcp/demo/). Sequence mirrors Azure/AWS: data-flow → Engineer ACL/sources/traces → Manager flips.

| # | Asset | What it shows |
| --- | --- | --- |
| 01 | `01-data-flow.png` | GCP Gather → Plan → Act → Cite (Agent Search + Memory Bank) |
| 02 | `02-engineer-acl.png` | Engineer Access panel |
| 03 | `03-engineer-knowledge.png` | Knowledge retrieve via Agent Search |
| 04 | `04-engineer-memory.png` | Memory Bank sources |
| 05 | `05-engineer-acl-deny.png` | Finance KB denied for Engineer |
| 06 | `06-engineer-traces-drilldown.png` | LangSmith-style traces / spans |
| 07 | `07-manager-acl.png` | Manager Access flipped |
| 08 | `08-manager-pnl-oncall.png` | P&L allowed · on-call policy denied |
| 09 | `09-manager-tools-skills.png` | Budgets tool + cost skill |
| — | [`demo-walkthrough.mp4`](../../assets/gcp/demo/demo-walkthrough.mp4) | Same order (~27s) |

## Setup scripts

| Script | Purpose |
| --- | --- |
| `setup-memory-bank.sh` | Agent Engine Memory Bank (Foundry Memory analogue) |
| `setup-agent-search.sh` | Agent Search data store + engine + seed ingest (Foundry IQ analogue) |
| `setup-firestore-index.sh` | Optional Firestore interim knowledge |

## Teardown

```bash
./gcp/scripts/destroy.sh
```
