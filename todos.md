# Implementation status

| ID | Feature | Status | Notes |
| --- | --- | --- | --- |
| F11 | Azure provision + seed + run | ✅ done | |
| F12 | Foundry IQ knowledge retrieve | ✅ done | Basic search `srch-agentctx-bsc` + KB `agent-context-kb` |
| F13 | Foundry Agent memory (all types) | ✅ done | Store `agent-context-memory` exists; client maps 5 types |
| F14 | Free OpenRouter embed | ✅ done | `nvidia/nemotron-3.5-embed-1b:free` + seed presets |
| F15 | No local Azure fallbacks | ✅ done | `AZURE_REQUIRE_CLOUD_SERVICES=true` |
| F16 | AWS AgentCore + AOSS knowledge | ✅ done | Secrets Manager · AgentCore Memory · AOSS presets; Bedrock KB deferred (embed RPM 0) |
| F17 | AWS demo media + docs | ✅ done | `assets/aws/demo/` · diagrams · BOM |
| F18 | GCP Agent Search + Memory Bank | ✅ done | Secret Manager · Agent Search · Memory Bank; Firestore optional interim |
| F19 | GCP demo media + docs | ✅ done | `assets/gcp/demo/` 01–09 + walkthrough · landing/BOM |

## Optional / polish (not blockers for demo)

| Item | Notes |
| --- | --- |
| Terraform ↔ live drift (Azure) | Live search is `srch-agentctx-bsc`; Foundry IQ/memory still mostly via `azure/scripts/setup-*.sh` |
| Memory E2E smoke (Azure) | Store exists; worth one chat turn to confirm write/read after RBAC fix |
| Helm / AKS / EKS deploy | Local ports 5776/5787; cloud deploy path not required for local demos |
| Bedrock KB cutover | Raise Titan/Cohere embed RPM, then `setup-bedrock-kb.sh` + `AWS_KNOWLEDGE_BACKEND=bedrock-kb` |

## Runtime

- UI http://localhost:5776
- AWS `/health` → `search: opensearch-serverless`, `memory: bedrock-agentcore-memory`, `mode: aws-agentcore`
- Azure `/health` → `search: foundry-iq`, `memory: foundry-agent-memory`, `mode: azure-foundry`
- GCP `/health` → `search: agent-search`, `memory: vertex-memory-bank`, `mode: gcp-agent-engine`
