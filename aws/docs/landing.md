# AWS stack — landing

Independent AWS deployment of Agent Context (`CLOUD_TARGET=aws`), mirrored to the Azure Foundry stack using **Amazon Bedrock AgentCore** natives where available.

## Capability map (Azure ↔ AWS)

| Capability | Azure | AWS (this stack) |
| --- | --- | --- |
| Vault | Key Vault | **Secrets Manager** |
| Knowledge / RAG | AI Search + Foundry IQ KB | **OpenSearch Serverless + embed presets** (interim); **Bedrock Knowledge Bases** when account embed RPM &gt; 0 |
| Memory | Foundry Agent Memory (eastus2) | **Bedrock AgentCore Memory** |
| IAM / runtime | Entra + managed identity | IAM roles for Bedrock / agent runtime + AOSS data access |
| Observability | LangSmith | LangSmith (same app tracing) |
| Deploy | Terraform + Helm under `azure/` | Terraform + Helm under `aws/` |

### Knowledge backend note

**Foundry IQ analogue on AWS is Bedrock Knowledge Bases.** That path requires a Bedrock embedding model (Titan Embed V2 or Cohere Embed) at ingest/retrieve time.

On some accounts on-demand embed **RPM quota is 0**, so Bedrock KB ingest fails with 429s. Until that quota is raised:

| Mode | Env | Behavior |
| --- | --- | --- |
| **Interim (default)** | `AWS_KNOWLEDGE_BACKEND=aoss-openrouter` | App searches **AOSS** with vectors from **`data/presets/embed_presets.json`** (or live OpenRouter). **No dummy/zero vectors.** BM25 ACL fallback if query embed fails. |
| Target | `AWS_KNOWLEDGE_BACKEND=bedrock-kb` | Bedrock KB Retrieve after `setup-bedrock-kb.sh` when embed RPM &gt; 0. |

## Docs

| Doc | Link |
| --- | --- |
| Architecture | [`architecture.md`](architecture.md) · [`assets/aws/diagrams/architecture.mmd`](../../assets/aws/diagrams/architecture.mmd) |
| Data flow | [`data-flow.md`](data-flow.md) · [`assets/aws/diagrams/data-flow.mmd`](../../assets/aws/diagrams/data-flow.mmd) |
| Deployment | [`deployment.md`](deployment.md) |
| BOM | [`common/docs/bom.md`](../../common/docs/bom.md) |

## Steps

```bash
aws sts get-caller-identity
./aws/scripts/provision.sh   # Terraform + AgentCore Memory + AOSS seed index
./aws/scripts/start.sh
```

Check: `curl -s http://localhost:5787/health | jq .cloud`  
Expected: `mode: aws-agentcore`, `search: opensearch-serverless`, `memory: bedrock-agentcore-memory`.

## ACL variance (same matrix as Azure)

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

Media lives in [`assets/aws/demo/`](../../assets/aws/demo/). Sequence mirrors Azure: data-flow → Engineer ACL/sources/traces → Manager flips.

| # | Asset | What it shows |
| --- | --- | --- |
| 01 | `01-data-flow.png` | AWS Gather → Plan → Act → Cite (AOSS + AgentCore Memory) |
| 02 | `02-engineer-acl.png` | Engineer Access panel |
| 03 | `03-engineer-knowledge.png` | Knowledge retrieve via AOSS |
| 04 | `04-engineer-memory.png` | AgentCore Memory sources |
| 05 | `05-engineer-acl-deny.png` | Finance KB denied for Engineer |
| 06 | `06-engineer-traces-drilldown.png` | LangSmith-style traces / spans |
| 07 | `07-manager-acl.png` | Manager Access flipped |
| 08 | `08-manager-pnl-oncall.png` | P&L allowed · on-call denied |
| 09 | `09-manager-tools-skills.png` | Budgets tool + cost skill |
| — | `demo-walkthrough.mp4` | Same order (~25s) |

## Setup scripts

| Script | Purpose |
| --- | --- |
| `setup-agentcore-memory.sh` | AgentCore Memory (Foundry Memory analogue) |
| `setup-aoss-index.sh` | AOSS index + seed presets ingest (interim Foundry IQ) |
| `setup-bedrock-kb.sh` | Bedrock KB (target; needs embed RPM) |
| `generate_embed_presets.py` | Refresh `data/presets/embed_presets.json` |

## Teardown

```bash
./aws/scripts/destroy.sh
```
