# Agent Context

Multi-cloud agent platform (**Azure / GCP / AWS**) with OBO RBAC, multi-type memory, grounded RAG, role-gated tools/skills/MCP, PII redaction, guardrails, and a CopilotKit-style chat playground.

Spec: [`docs/spec.md`](docs/spec.md) · Routing: [`docs/agent-routing.md`](docs/agent-routing.md) · Requirements: [`docs/requirements.md`](docs/requirements.md) · Status: [`todos.md`](todos.md)

## Conceptual architecture

One application contract; three independent cloud backends. The chat UI and Agent API stay the same — `CLOUD_TARGET` selects the provider for vault, search/KB, and memory.

```mermaid
flowchart TB
  subgraph Clients
    UI["Chat UI<br/>React · Vite · :5776"]
  end

  subgraph Control["Agent control plane"]
    API["Agent API<br/>FastAPI · LangGraph · :5787"]
    IDP["Identity<br/>Keycloak + Ping OBO"]
    GR["Guardrails · PII redact · ACL"]
    TRACE["Observability<br/>LangSmith traces"]
  end

  subgraph Context["Context stack"]
    MEM["Memory<br/>short-term · episodic · long-term<br/>factual · procedural"]
    KNOW["Knowledge<br/>policies · KBs · ontology RAG"]
    TOOLS["Tools / skills / MCP<br/>+ sample RBAC APIs :5786"]
  end

  subgraph Clouds["Cloud backends — pick one"]
    AZ["Azure<br/>Key Vault · AI Search / Foundry IQ<br/>Foundry Agent Memory"]
    GC["GCP<br/>Secret Manager · Agent Search<br/>Memory Bank"]
    AW["AWS<br/>Secrets Manager · OpenSearch / Bedrock KB<br/>AgentCore Memory"]
  end

  UI -->|Bearer user token| API
  API --> IDP
  API --> GR
  API --> MEM
  API --> KNOW
  API --> TOOLS
  API --> TRACE
  MEM & KNOW --> AZ & GC & AW
```

| Concern | What stays common | What is cloud-native |
| --- | --- | --- |
| App + ports | Chat UI `:5776`, Agent API `:5787`, Sample APIs `:5786` | — |
| AuthZ | OBO, role + user ACL, mid-chat user switch hard-reset | IdP federation config |
| Memory / KB / secrets | Contracts + seed/ACL | Vault, search, memory implementation |
| Proof | Answer **sources**, LangSmith **traces**, evals | Provider health in `GET /health` |

## Cloud-specific docs

| Cloud | Landing / runbook | Architecture | Data flow | Deployment | Demo assets |
| --- | --- | --- | --- | --- | --- |
| **Azure** (wired) | [`azure/docs/landing.md`](azure/docs/landing.md) · [`run-azure.md`](azure/docs/run-azure.md) | [`architecture.md`](azure/docs/architecture.md) | [`data-flow.md`](azure/docs/data-flow.md) | [`deployment.md`](azure/docs/deployment.md) | [`assets/azure/`](assets/azure/) |
| **GCP** (Agent Search) | [`gcp/docs/landing.md`](gcp/docs/landing.md) · provision/`start` | [`architecture.md`](gcp/docs/architecture.md) | [`data-flow.md`](gcp/docs/data-flow.md) | [`deployment.md`](gcp/docs/deployment.md) | [`assets/gcp/`](assets/gcp/) |
| **AWS** (AgentCore) | [`aws/docs/landing.md`](aws/docs/landing.md) · provision/`start` | [`architecture.md`](aws/docs/architecture.md) | [`data-flow.md`](aws/docs/data-flow.md) | [`deployment.md`](aws/docs/deployment.md) | [`assets/aws/`](assets/aws/) |
| **Common / local** | [`common/docs/landing.md`](common/docs/landing.md) | [`architecture.md`](common/docs/architecture.md) | [`data-flow.md`](common/docs/data-flow.md) | [`deployment.md`](common/docs/deployment.md) | BOM: [`bom.md`](common/docs/bom.md) |

Conceptual diagrams (Mermaid sources): [`assets/common/diagrams/`](assets/common/diagrams/).

## Quick start (local)

```bash
cp .env.example .env   # if needed
./common/scripts/start.sh
```

- UI: http://localhost:5776  
- Agent API: http://localhost:5787  
- Sample APIs: http://localhost:5786  

**One app, one port set.** Switch clouds with `CLOUD_TARGET` — do not run separate UIs per cloud:

```bash
CLOUD_TARGET=azure ./azure/scripts/start.sh   # see azure/docs/run-azure.md
CLOUD_TARGET=gcp   ./gcp/scripts/provision.sh && ./gcp/scripts/start.sh
CLOUD_TARGET=aws   ./aws/scripts/provision.sh && ./aws/scripts/start.sh
```

`GET /health` reports which provider is active (`local` | `azure` | `gcp` | `aws`).  
GCP mode uses **Secret Manager + Agent Search + Memory Bank** (`mode: gcp-agent-engine`).  
AWS mode uses **Secrets Manager + OpenSearch Serverless (interim knowledge) + AgentCore Memory** (`mode: aws-agentcore`). Bedrock Knowledge Bases remain the Foundry IQ target once Bedrock embed RPM &gt; 0 (`AWS_KNOWLEDGE_BACKEND=bedrock-kb`).

| User | Password | Role | user_id |
| --- | --- | --- | --- |
| `engineer` | `engineer-pass` | Engineer | `engineer-001` |
| `manager` | `manager-pass` | Manager | `manager-001` |

**Demo prompts (ACL variance)**

Watch the left **Access** panel (● allowed / ○ denied) when switching Engineer ↔ Manager.

| Capability | As | Prompt | What to look for |
| --- | --- | --- | --- |
| Knowledge + sources | Engineer | `How do I rollback checkout?` | Grounded answer; **Sources → Knowledge**; runbooks ● |
| Memory | Engineer | follow-up: `Can you remind me what we covered just now?` | **Sources → Memory** |
| Tools / skills | Engineer | `Help with a deploy checklist using the deploy helper skill` | **Sources → Tools/Skills**; finance skill ○ |
| ACL deny (finance) | Engineer | `What is the Q1 P&L?` | Refused; Manager Finance Pack ○ in Access |
| ACL allow (finance) | Manager | `What is the Q1 P&L summary?` | Cite `kb-mgr-finance`; eng private notes ○ |
| ACL deny (on-call) | Manager | `What is the on-call ack time?` | Insufficient / `pol-oncall` ○ |
| Tools / skills | Manager | `Summarize remaining budget using the cost summary skill` | Budgets tool + cost skill; deploy helper ○ |
| PII redaction | Either | include email/SSN in a normal question | Prompt redacted in LangSmith (`[REDACTED_EMAIL]`, `[REDACTED_ID]`) |

Walkthroughs (data-flow → ACL → sources → **traces drill-down** → Manager flips):
- Azure: [`assets/azure/demo/`](assets/azure/demo/) — [Azure landing](azure/docs/landing.md)
- AWS: [`assets/aws/demo/`](assets/aws/demo/) — [AWS landing](aws/docs/landing.md)
- GCP: [`assets/gcp/demo/`](assets/gcp/demo/) — [GCP landing](gcp/docs/landing.md)

## Lifecycle

`start` · `stop` · `kill` · `pause` · `resume` · `teardown` under `common/scripts/` (and per-cloud wrappers).

## Seed

```bash
./scripts/seed_data.sh
```

## Evals

```bash
PYTHONPATH=apps/shared python3 evals/test_rbac_variance.py
```
