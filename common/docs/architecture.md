# Architecture — common / local

Cloud-agnostic control plane. Diagram: [`assets/common/diagrams/conceptual-architecture.mmd`](../../assets/common/diagrams/conceptual-architecture.mmd).

```mermaid
flowchart TB
  UI[Chat UI :5776] --> API[Agent API :5787]
  API --> IdP[Keycloak / Ping OBO]
  API --> Plan[Intent planner]
  Plan --> Mem[Memory adapter]
  Plan --> Know[Knowledge adapter]
  Plan --> Tools[Tools / skills / sample APIs]
  API --> Trace[LangSmith]
```

See [`docs/agent-routing.md`](../../docs/agent-routing.md) and [`docs/spec.md`](../../docs/spec.md) §§4–8.
