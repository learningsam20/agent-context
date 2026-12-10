# Bill of materials

## Common / local process set

| Component | Tech | Port / location |
| --- | --- | --- |
| Chat UI | React, Vite, CopilotKit-style client | `:5776` |
| Agent API | FastAPI, intent-plan LangGraph pipeline | `:5787` |
| Sample APIs | FastAPI RBAC demos (deployments, incidents, budgets) | `:5786` |
| Identity | Keycloak (+ optional Ping federation) | `:5788` |
| ACL / seed | `data/acl/acl.yaml`, `data/seed/**` | repo |
| Embed presets | Seed vectors for AOSS knn | `data/presets/embed_presets.json` |
| Observability | LangSmith (cloud) | project `agent-context` / configured |
| Planner + answer LLM | OpenRouter chat | `.env` `OPENROUTER_CHAT_MODEL=openrouter/free` |

## Azure (wired)

| Capability | Product | Typical name |
| --- | --- | --- |
| Resource group | Azure RG | `rg-agentctx-*` |
| Secrets | Key Vault | `kvagentctx*` |
| Knowledge index | AI Search (Basic+) | `srch-agentctx-bsc` / index `agent-context-chunks` |
| Foundry IQ | Knowledge source + knowledge base | `agent-context-ks` / `agent-context-kb` |
| Foundry account | AIServices | `aifagentctxeus2` (**eastus2** for Memory) |
| Foundry project | Cognitive Services project | `agentctx` |
| Memory | Foundry Memory store | `agent-context-memory` |
| IaC | Terraform + Helm | `azure/terraform`, `azure/helm` |

## AWS (AgentCore — wired)

| Capability | Product | Typical name / env |
| --- | --- | --- |
| Secrets | Secrets Manager | `{prefix}/OPENROUTER-API-KEY` |
| Knowledge (interim) | OpenSearch Serverless + seed embed presets | `AWS_AOSS_INDEX_NAME=agent-context-chunks-384` · `AWS_KNOWLEDGE_BACKEND=aoss-openrouter` |
| Knowledge (target) | Bedrock Knowledge Bases (+ S3 seed, AOSS vectors) | `AWS_BEDROCK_KB_ID` · `AWS_KNOWLEDGE_BACKEND=bedrock-kb` (needs embed RPM &gt; 0) |
| Memory | Bedrock AgentCore Memory | `AWS_AGENTCORE_MEMORY_ID` |
| Seed corpus object store | S3 | `AWS_S3_KNOWLEDGE_BUCKET` |
| Runtime IAM | IAM roles | `agentctx-*-bedrock-kb`, `agentctx-*-agent-runtime` |
| IaC | Terraform + Helm | `aws/terraform`, `aws/helm` |
| Demo media | Stills + walkthrough | [`assets/aws/demo/`](../../assets/aws/demo/) |

## GCP (Agent Engine — wired)

| Capability | Product | Typical name / env |
| --- | --- | --- |
| Secrets | Secret Manager | `{prefix}-OPENROUTER-API-KEY` |
| Knowledge | **Agent Search** (ex–Vertex AI Search / Discovery Engine) | `GCP_AGENT_SEARCH_DATA_STORE_ID` · `GCP_AGENT_SEARCH_ENGINE_ID` · `GCP_KNOWLEDGE_BACKEND=agent-search` |
| Knowledge (optional interim) | Firestore + seed embed presets | `GCP_KNOWLEDGE_BACKEND=firestore-openrouter` |
| Memory | Vertex AI Agent Engine Memory Bank | `GCP_MEMORY_BANK_ENGINE_ID` |
| Seed corpus object store | GCS | `GCP_GCS_KNOWLEDGE_BUCKET` |
| IaC | Terraform + Helm | `gcp/terraform`, `gcp/helm` |
| Demo media | Stills + walkthrough | [`assets/gcp/demo/`](../../assets/gcp/demo/) |

## Agent pipeline BOM (logic)

| Stage | Implementation |
| --- | --- |
| Gather | Memory read + knowledge retrieve (Foundry IQ / AOSS / Agent Search / Firestore / Bedrock KB / Memory Bank) + skill/tool catalogs |
| Plan | LLM JSON intent (`docs/agent-routing.md`) via OpenRouter |
| Act | Selected sample APIs + thin skills |
| Cite | `sources`: memory, knowledge, tools, skills |
| Trace | LangSmith spans per stage |
