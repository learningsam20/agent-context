# Azure stack — landing

Wired Azure deployment of Agent Context (`CLOUD_TARGET=azure`).

## Services in use

| Capability | Azure resource |
| --- | --- |
| Vault | Key Vault |
| Knowledge | AI Search + Foundry IQ KB (`agent-context-kb`) |
| Memory | Foundry Memory on **eastus2** (`aifagentctxeus2` / `agentctx`) |
| Deploy | Terraform + Helm under `azure/` |
| Observability | LangSmith |

## Docs

| Doc | Link |
| --- | --- |
| Architecture | [`architecture.md`](architecture.md) |
| Data flow | [`data-flow.md`](data-flow.md) |
| Deployment | [`deployment.md`](deployment.md) |
| Runbook | [`run-azure.md`](run-azure.md) |
| Routing | [`docs/agent-routing.md`](../../docs/agent-routing.md) |

```mermaid
flowchart TB
  UI[Chat UI] --> API[Agent API]
  API --> KV[Key Vault]
  API --> SRCH[AI Search / Foundry IQ]
  API --> MEM[Foundry Memory eastus2]
  API --> Tools[Sample APIs]
  API --> LS[LangSmith]
```

## ACL variance (demo highlight)

Policy source: [`data/acl/acl.yaml`](../../data/acl/acl.yaml). The playground **Access** panel shows ● allowed / ○ denied for the signed-in user. Switch **Engineer** ↔ **Manager** mid-demo to see the matrix flip.

| Asset / capability | Engineer (`engineer-001`) | Manager (`manager-001`) |
| --- | --- | --- |
| Engineering Runbooks | ● allowed | ● allowed (oversight grant) |
| Engineer Personal Onboarding Notes | ● user-id only | ○ denied |
| Manager Finance Pack | ○ denied | ● role ∩ user_id |
| HR Compensation Guidelines | ○ denied | ● role |
| Shared Product FAQ | ● both roles | ● both roles |
| Cross-Functional Launch Checklist | ● Engineer role | ● via `manager-001` user grant |
| Engineering On-Call Policy | ● allowed | ○ denied |
| Quarterly Budget / Hiring policies | ○ denied | ● allowed |
| `skill-deploy-helper` / `mcp-search-eng` / deployments API | ● | ○ |
| `skill-cost-summary` / `mcp-search-finance` / budgets API | ○ | ● |

## Demo assets (ordered walkthrough)

Media lives in [`assets/azure/demo/`](../../assets/azure/demo/). Each still has a **Demo · NN / …** header naming what is on screen. Sequence starts with the data-flow diagram, then Engineer ACL/sources/traces, then Manager ACL flips.

| # | Asset | What it shows |
| --- | --- | --- |
| 01 | `01-data-flow.png` | Gather → Plan → Act → Cite (+ span names to expand) |
| 02 | `02-engineer-acl.png` | Engineer Access: finance/HR ○ · eng KBs/on-call ● |
| 03 | `03-engineer-knowledge.png` | Rollback · Sources → Knowledge |
| 04 | `04-engineer-memory.png` | Follow-up · Sources → Memory |
| 05 | `05-engineer-acl-deny.png` | Q1 P&L refused (finance KB denied) |
| 06 | `06-engineer-traces-drilldown.png` | Traces expanded: `acl.resolve` JSON · `plan.intent` · tools |
| 07 | `07-manager-acl.png` | Manager Access flipped (finance/HR ● · eng private/on-call ○) |
| 08 | `08-manager-pnl-oncall.png` | P&L allowed + on-call insufficient |
| 09 | `09-manager-tools-skills.png` | Budgets tool + cost-summary skill |
| — | `demo-walkthrough.mp4` | Same order (~25s), longer hold on traces drill-down |

Lifecycle: `./azure/scripts/start.sh` (restarts agent-api with `.generated/env`).
