# Architecture — AWS (AgentCore)

Independent AWS deployment of the shared Agent Context app. Diagram source: [`assets/aws/diagrams/architecture.mmd`](../../assets/aws/diagrams/architecture.mmd).

```mermaid
flowchart TB
  UI["Chat UI :5776<br/>Sources · Traces · ACL"] --> API["Agent API :5787<br/>LangGraph · OBO · ACL"]
  API --> SM["Secrets Manager"]
  API --> AOSS["OpenSearch Serverless<br/>agent-context-chunks-384"]
  API --> OR["OpenRouter<br/>chat + embed presets"]
  API --> MEM["AgentCore Memory"]
  AOSS -. optional later .-> KB["Bedrock Knowledge Bases"]
  API --> Tools["Sample APIs :5786"]
  API --> LS["LangSmith"]
```

| Layer | AWS / external resource |
| --- | --- |
| Secrets | Secrets Manager (`{prefix}/OPENROUTER-API-KEY`) |
| Knowledge (interim) | **OpenSearch Serverless** index `agent-context-chunks-384` + **`data/presets/embed_presets.json`** (BM25 fallback) |
| Knowledge (target) | Bedrock KB + S3 data source + AOSS vectors + Titan/Cohere embed |
| Memory | AgentCore Memory (`create_event` / `list_events` / `retrieve_memory_records`) |
| AuthZ | App OBO + `data/acl/acl.yaml` (same as Azure) |

## Why AOSS first (not Bedrock KB alone)

Bedrock Knowledge Bases is the product-level mirror of **Azure Foundry IQ**, but it **must** call a Bedrock embedding model for ingest and query. If the account’s on-demand Titan/Cohere embed RPM is **0**, KB sync never completes.

AOSS was already provisioned as the KB vector store; pointing the app at AOSS directly reuses that infra. Document vectors come from **`data/presets/embed_presets.json`** (seed presets or OpenRouter) — never all-zero placeholders. Switch with `AWS_KNOWLEDGE_BACKEND=bedrock-kb` when ready.
