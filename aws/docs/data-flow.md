# Data flow — AWS AgentCore

Intent-first turn path on the wired AWS stack. Mermaid source: [`assets/aws/diagrams/data-flow.mmd`](../../assets/aws/diagrams/data-flow.mmd).

```mermaid
sequenceDiagram
  actor User
  participant UI as Chat UI
  participant API as Agent API
  participant SM as Secrets Manager
  participant MEM as AgentCore Memory
  participant OR as OpenRouter
  participant AOSS as OpenSearch Serverless
  participant Tools as Sample APIs
  participant LS as LangSmith

  User->>UI: Engineer or Manager message
  UI->>API: Bearer token
  API->>API: PII · guardrails · ACL snapshot
  API->>SM: Resolve secrets
  par ACL-filtered gather
    API->>MEM: list_events / retrieve_memory_records
    API->>OR: Embed query via presets / OpenRouter
    API->>AOSS: knn or BM25 + kb_or_policy_id filter
  end
  API->>API: Intent plan
  opt tools/skills
    API->>Tools: Role-gated sample APIs
  end
  API->>OR: Chat completion (openrouter/free)
  API->>MEM: create_event (short-term write)
  API->>LS: Spans
  API-->>UI: Answer + sources + traces
```

When `AWS_KNOWLEDGE_BACKEND=bedrock-kb`, the AOSS/OpenRouter retrieve step is replaced by Bedrock KB `Retrieve` (still ACL-filtered in-app on `kb_or_policy_id`).

ACL variance + demo media: [`landing.md`](landing.md) · [`assets/aws/demo/`](../../assets/aws/demo/).
