# Data flow — GCP

Diagram source: [`assets/gcp/diagrams/data-flow.mmd`](../../assets/gcp/diagrams/data-flow.mmd).

```mermaid
sequenceDiagram
  participant U as User (Engineer/Manager)
  participant UI as Chat UI :5776
  participant API as Agent API :5787
  participant SM as Secret Manager
  participant MEM as Memory Bank
  participant AS as Agent Search
  participant OR as OpenRouter
  participant Tools as Sample APIs :5786
  participant LS as LangSmith

  U->>UI: Chat + role session
  UI->>API: Bearer + message
  API->>SM: Resolve OPENROUTER key
  API->>MEM: Gather user/app memory
  API->>AS: Search + ACL filter (kb_or_policy_id)
  API->>OR: Plan + answer (free model)
  API->>Tools: OBO tool calls (role-gated)
  API->>MEM: Write short-term / factual
  API->>LS: Trace spans
  API-->>UI: Answer + sources + ACL view
```

1. User authenticates → access token with role + user_id.
2. Chat UI → Agent API with Bearer token.
3. **Gather:** Memory Bank read + **Agent Search** retrieve; ACL applied on `kb_or_policy_id`.
4. **Plan / Act:** OpenRouter free chat; OBO to sample APIs.
5. **Cite / Trace:** Sources + LangSmith; Memory Bank write-back.
