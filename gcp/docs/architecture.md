# Architecture — GCP (Agent Engine + Agent Search)

Independent GCP deployment of the shared Agent Context app. Diagram source: [`assets/gcp/diagrams/architecture.mmd`](../../assets/gcp/diagrams/architecture.mmd).

```mermaid
flowchart TB
  UI["Chat UI :5776<br/>Sources · Traces · ACL"] --> API["Agent API :5787<br/>LangGraph · OBO · ACL"]
  API --> SM["Secret Manager"]
  API --> AS["Agent Search<br/>Discovery Engine"]
  API --> OR["OpenRouter chat"]
  API --> MEM["Vertex Memory Bank"]
  API --> Tools["Sample APIs :5786"]
  API --> LS["LangSmith"]
```

| Layer | GCP / external resource |
| --- | --- |
| Secrets | Secret Manager (`{prefix}-OPENROUTER-API-KEY`) |
| Knowledge | **Agent Search** data store + search engine (`GCP_KNOWLEDGE_BACKEND=agent-search`) |
| Memory | Agent Engine Memory Bank (`memories:generate` / `memories:retrieve`) |
| Seed | GCS `gs://{prefix}-knowledge/agent-search/` |
| AuthZ | App OBO + `data/acl/acl.yaml` (filter on `kb_or_policy_id` structData) |

## Why Agent Search (not Firestore / Vector Search)

**Agent Search** is the managed enterprise search / RAG product (Foundry IQ analogue). Firestore was only considered as a free-tier interim; Vertex AI Vector Search is a raw vector index with serving-node cost. Default path is Agent Search.
