# Data flow — Azure

Intent-first turn path on the wired Azure stack. Mermaid source: [`assets/azure/diagrams/data-flow.mmd`](../../assets/azure/diagrams/data-flow.mmd).

```mermaid
sequenceDiagram
  actor User
  participant UI as Chat UI :5776
  participant API as Agent API :5787
  participant IdP as Keycloak/Ping
  participant Plan as Intent planner LLM
  participant Mem as Foundry Memory eastus2
  participant IQ as AI Search / Foundry IQ
  participant Tools as Sample APIs :5786
  participant Trace as LangSmith

  User->>UI: Message (Engineer or Manager)
  UI->>API: Bearer access token
  API->>IdP: Validate + OBO exchange
  API->>API: PII redact · guardrails · ACL
  par Gather candidates
    API->>Mem: Read multi-type memory
    API->>IQ: ACL-filtered retrieve
  end
  API->>Plan: Intent JSON plan
  alt Tools / skills selected
    API->>Tools: Selected sample APIs only
  end
  API->>Plan: Generate from selected evidence
  API->>Mem: Write short-term + episodic
  API->>Trace: plan · memory · retrieve · tools · llm
  API-->>UI: Answer + sources + traces
```

## Steps

1. User signs in as **Engineer** or **Manager** (local demo tokens or Keycloak/Ping).
2. Chat UI calls Agent API with Bearer token; API performs **OBO** for protected audiences.
3. **Gather:** ACL-filtered memory read (Foundry Memory, `eastus2`) + Foundry IQ / AI Search retrieve.
4. **Plan:** LLM emits intent JSON (`use_memory`, `use_knowledge`, `tools[]`, `skills[]`, `primary`) — no keyword routers.
5. **Act:** Only planned tools/skills run (e.g. deployments for Engineer, budgets for Manager).
6. **Cite:** Response `sources` lists memory / knowledge / tools / skills actually used.
7. **Persist:** short-term `last_turn` + episodic `last_question` written for continuity.
8. **Observe:** LangSmith spans for acl, memory, retrieve, plan, tools, llm (UI Traces panel).

## Role variance examples

| Role | Typical plan | Azure / app surfaces |
| --- | --- | --- |
| Engineer | knowledge runbooks, `deployments`, `skill-deploy-helper` | IQ chunks with eng KB IDs; sample deployments API |
| Manager | finance KB, `budgets`, `skill-cost-summary` | Manager-only KB filter; budgets API |
| Either | memory-primary on conversational recall | Foundry memory scopes `user-{id}-*` |

ACL variance matrix + demo media (Engineer vs Manager allow/deny): [`landing.md`](landing.md) · [`assets/azure/demo/`](../../assets/azure/demo/).
