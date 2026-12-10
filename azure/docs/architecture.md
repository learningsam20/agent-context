# Architecture — Azure

Independent Azure deployment of the shared Agent Context app. Diagram source: [`assets/azure/diagrams/architecture.mmd`](../../assets/azure/diagrams/architecture.mmd).

```mermaid
flowchart TB
  subgraph Client
    UI["Chat UI :5776<br/>Sources · Traces · ACL"]
  end
  subgraph Control
    API["Agent API :5787<br/>OBO · PII · Guardrails · Intent plan"]
    SAMPLE["Sample APIs :5786"]
    LS["LangSmith"]
  end
  subgraph Azure
    KV["Key Vault"]
    SRCH["AI Search + Foundry IQ KB"]
    AIF["AIServices Foundry eastus2"]
    MEM["Memory store"]
  end
  UI --> API
  API --> SAMPLE
  API --> LS
  API --> KV
  API --> SRCH
  API --> AIF --> MEM
```

## Mapping

| Capability | Azure resource | Notes |
| --- | --- | --- |
| Secrets | Key Vault `kvagentctx*` | Non-secret config in `.env` / `.generated/env` |
| Knowledge / policies | AI Search index `agent-context-chunks` + Foundry IQ KB `agent-context-kb` | Logical multi-KB via `kb_or_policy_id` + ACL |
| Memory | Foundry project `agentctx` on `aifagentctxeus2` (**eastus2**) | Memory stores unsupported in `eastus` |
| Models (planner / answer) | OpenRouter (app) + Foundry chat/embed deploys for memory store | |
| Observability | LangSmith | Session restore + Traces panel |

Routing design: [`docs/agent-routing.md`](../../docs/agent-routing.md) · Runbook: [`run-azure.md`](run-azure.md).
