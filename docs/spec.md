# Multi-Cloud Agent Context Platform — Specification

**Status:** Draft v0.1  
**Source:** `docs/requirements.md` + stakeholder decisions (2026-03-09)  
**Audience:** Implementers building Azure, GCP, and AWS stacks plus the shared CopilotKit app

---

## 1. Problem

Build a multi-hyperscaler AI agent platform that unifies **app- and user-scoped memory**, **enterprise context**, and **knowledge** (ontology + document RAG) so a CopilotKit chatbot can answer with **grounded, OBO-authorized, role- and user-aware** responses — using cloud-native free-tier services by default on **Azure, GCP, and AWS**.

---

## 2. Goals

| ID | Goal |
| --- | --- |
| G1 | Ship **three independent** cloud stacks (Azure, GCP, AWS), each MVP-complete with the same capability set. |
| G2 | Provide a CopilotKit chatbot (React/Vite as needed) that switches between **Engineer** and **Manager** users and demonstrates real RBAC. |
| G3 | Persist and retrieve **long-term, short-term, episodic, factual, and procedural** memory, scoped to **app** and **user**. |
| G4 | Ingest documents, maintain ontology, and run RAG against **cloud-native AI search / vector stores**. |
| G5 | Enforce access via **OBO tokens**; gate **policy docs by role**, **skills/agents/MCP by role**, and **knowledge bases by role and user ID**. |
| G6 | Redact PII, apply guardrails, emit **grounded answers with references**, and run **evals**. |
| G7 | Operate via **start / stop / kill / pause / resume / teardown** scripts; secrets in **cloud vaults**; non-secret config via **`.env`**. |
| G8 | Document each cloud (and common) with landing page, architecture, BOM, data-flow, and deployment diagrams. |

### Non-goals (v1)

| ID | Non-goal |
| --- | --- |
| NG1 | Multi-tenant SaaS productization / billing. |
| NG2 | Custom model training or fine-tuning. |
| NG3 | Production HA/SLA commitments beyond free-tier limits. |
| NG4 | Simulated IdP users or fabricated “temp” production datasets as the system of record. **Sample docs for testing are allowed** and must be loaded only via `seed_data.sh`. |
| NG5 | A single shared multi-cloud data plane. Resources remain **native to each cloud**; cross-hyperscaler leverage is through **parallel stacks + federated identity**, not one shared store. |

---

## 3. Personas and demo users

| Persona | Role claim | Intent |
| --- | --- | --- |
| Engineer | `Engineer` | Access engineer-mapped policy docs, engineer-allowed skills/agents/MCP, and KBs granted to that user ID (and role where applicable). |
| Manager | `Manager` | Access manager-mapped policy docs, manager-allowed skills/agents/MCP, and KBs granted to that user ID (typically broader). |

UI must allow selecting either user. **Mid-chat user switch hard-resets the session** (no carry-over of prior user memory, tools, or retrieved chunks).

Identity providers: **Keycloak + Ping** (federation). Native login uses real IdP credentials for the two users — not mock auth.

---

## 4. Architecture overview

```
┌─────────────────────────────────────────────────────────────┐
│  CopilotKit Chat UI (React / Vite)                          │
│  User switch: Engineer | Manager                            │
└────────────────────────────┬────────────────────────────────┘
                             │ user access token
                             ▼
┌─────────────────────────────────────────────────────────────┐
│  Agent API (LangGraph / LangChain)                          │
│  OBO exchange → downstream tokens                           │
│  Guardrails · PII · Memory · RAG · Tools / MCP              │
└──────┬──────────────┬──────────────┬────────────────────────┘
       │              │              │
       ▼              ▼              ▼
  Sample RBAC     Cloud-native    Cloud-native
  APIs (role)     memory          search / KB
       │              │              │
       └──────────────┴──────────────┘
                Secrets ← cloud vault
                Config  ← .env (non-secrets)
```

**Topology:** three independent deployments (`azure/`, `gcp/`, `aws/`) plus `common/`. Same app contracts; cloud-specific IaC, Helm, and scripts.

**Identity:** Keycloak + Ping issue user tokens. The agent exchanges them via **OBO** before calling protected APIs and knowledge services.

---

## 5. Authorization model

### 5.1 OBO (required)

1. User authenticates via Keycloak / Ping; UI holds a user access token.
2. Agent API validates the token, then performs **on-behalf-of** exchange to obtain a downstream token for each protected resource audience.
3. All knowledge, policy, memory (user-scoped), sample RBAC APIs, and role-gated MCP/tool calls use the **OBO token** (or derived claims), never a standing god-mode service principal for user data paths.
4. Service principals may exist only for bootstrap, seeding, and infra — not for answering user queries against user-gated KBs.

### 5.2 Control planes

| Resource | Control | Rule |
| --- | --- | --- |
| Policy documents | **Role** | Doc (or collection) tagged `Engineer`, `Manager`, or both. Token role must intersect. |
| Skills | **Role** | Skill manifest lists `allowed_roles`. |
| Agents | **Role** | Agent definition lists `allowed_roles`. |
| MCP servers / tools | **Role** | MCP gateway or tool metadata lists `allowed_roles`. |
| Knowledge bases | **Role and user ID** | KB grant must allow the caller’s **role** and/or **user ID** per ACL entry. Both dimensions are supported. |
| Sample APIs | **Role** | Dedicated sample APIs demonstrate role-based allow/deny for integration and evals. |

### 5.3 Denial behavior

| Condition | Behavior |
| --- | --- |
| Missing/invalid user token | HTTP 401; chat shows re-auth. |
| OBO exchange fails | HTTP 403; no ungrounded fallback using elevated credentials. |
| Role cannot use skill/agent/MCP | Tool hidden or rejected; user-visible “not permitted for your role”. |
| Policy doc not mapped to role | Excluded from retrieval. |
| KB not granted to user ID / role | Excluded from retrieval filters. |
| Retrieval empty after ACL filters | **Refuse** with “no accessible sources”; do **not** invent an ungrounded answer for knowledge questions. |

### 5.4 ACL shape (normative)

```yaml
# Conceptual ACL (store implementation is cloud-native per stack)
knowledge_base:
  id: kb-eng-runbooks
  allowed_roles: [Engineer, Manager]
  allowed_user_ids: []          # empty = role-only; non-empty = intersection or union per policy below
  grant_mode: union             # union | intersection (default: union)
policy_doc:
  id: pol-change-mgmt
  allowed_roles: [Manager]
skill:
  id: skill-deploy-helper
  allowed_roles: [Engineer]
```

**Default `grant_mode` for KBs:** `union` (role **or** user ID). Configurable per KB to `intersection` (role **and** user ID) when stricter control is required.

---

## 6. Functional requirements

### 6.1 Memory — FR-MEM

| ID | Requirement |
| --- | --- |
| FR-MEM-01 | Support memory types: **long-term, short-term, episodic, factual, procedural**. |
| FR-MEM-02 | Scope every memory record to **app** and/or **user**; user-scoped reads/writes require OBO identity. |
| FR-MEM-03 | Use **cloud-native** memory/store services per stack (free tier default). |
| FR-MEM-04 | Define precedence: when app-scoped and user-scoped keys collide, **user-scoped wins** for that user; app-scoped remains fallback for shared facts. |
| FR-MEM-05 | Short-term memory has a configurable max token/message budget; on overflow, **evict oldest** turns (documented in `.env`). |

### 6.2 Enterprise context — FR-CTX

| ID | Requirement |
| --- | --- |
| FR-CTX-01 | Ingest/use cloud-native enterprise context available to the OBO identity (directory/profile attributes from Keycloak/Ping claims at minimum). |
| FR-CTX-02 | Inject context into the agent as structured state (not free-text secrets). |
| FR-CTX-03 | Refresh claims on session start and on re-auth; do not cache another user’s context across switches. |

### 6.3 Ontology and ingestion — FR-ONT / FR-ING

| ID | Requirement |
| --- | --- |
| FR-ONT-01 | Maintain an ontology (v1: versioned JSON Schema / taxonomy store acceptable; RDF/OWL optional stretch). |
| FR-ING-01 | Ingest documents into cloud-native search/vector indexes with chunking + embeddings (OpenRouter free embedding models by default). |
| FR-ING-02 | Supported seed/test formats: Markdown, PDF, plain text (extendable). |
| FR-ING-03 | Re-ingest is **idempotent upsert** by document ID; deletes tombstone chunks and remove from index. |
| FR-ING-04 | Reject corrupt/unsupported/oversized files with a clear error; do not partially index without marking status `partial`. |

### 6.4 RAG and grounding — FR-RAG

| ID | Requirement |
| --- | --- |
| FR-RAG-01 | RAG against cloud-native AI search indexes / vector stores (free tier default per cloud). |
| FR-RAG-02 | Apply ACL filters **before** or **as** retrieval constraints using OBO-derived user ID and roles. |
| FR-RAG-03 | Every knowledge answer includes **references**: `source_id`, `title`, `uri`, `snippet`, `score`. |
| FR-RAG-04 | Zero hits after ACL → refuse (see §5.3). |
| FR-RAG-05 | Partial grounding: only claim what citations support; mark uncertainty or omit unsupported claims. |

### 6.5 Chatbot — FR-CHAT

| ID | Requirement |
| --- | --- |
| FR-CHAT-01 | CopilotKit-based chat UI; additional UI in React + Vite. |
| FR-CHAT-02 | Select Engineer or Manager; show active role and user ID. |
| FR-CHAT-03 | Stream responses when the model provider supports it; on client disconnect, cancel the graph run and **do not** persist partial memory unless the turn committed successfully. |
| FR-CHAT-04 | Render citations in the UI from FR-RAG-03 objects. |
| FR-CHAT-05 | Local UI processes bind to the **5776+** port block (§8.1); defaults are overridable via `.env` but must stay in-block unless documented. |

### 6.6 Safety — FR-PII / FR-GRD

| ID | Requirement |
| --- | --- |
| FR-PII-01 | PII redaction on **ingest, prompts, responses, and logs** (configurable toggles in `.env`, all on by default for logs). |
| FR-PII-02 | Minimum categories: email, phone, government ID patterns, common name+account combos (detector pluggable per cloud). |
| FR-GRD-01 | Guardrails on user input and model output (blocked topics, jailbreak heuristics, tool allowlists). |
| FR-GRD-02 | Prefer cloud-native safety services when free tier exists; otherwise LangGraph middleware. **Fail closed** on safety service hard errors for user-facing generations. |

### 6.7 Evals — FR-EVAL

| ID | Requirement |
| --- | --- |
| FR-EVAL-01 | Eval suite covers: groundedness/citation accuracy, RBAC allow/deny, role-gated tools, PII leakage, basic memory recall. |
| FR-EVAL-02 | Golden cases use **seeded sample docs** and real Keycloak/Ping role claims (via test users). |
| FR-EVAL-03 | Free-model flake policy: retry up to N=3; record variance; **advisory** in v1 (does not block deploy) unless `EVAL_GATE=hard` in `.env`. |

### 6.8 Integrations — FR-MCP / FR-API

| ID | Requirement |
| --- | --- |
| FR-API-01 | Provide **sample APIs** that enforce role-based access for Engineer vs Manager (used by agent tools and evals). |
| FR-MCP-01 | Expose cloud-native MCPs where they shorten access to search, memory, vault metadata, or cloud APIs. |
| FR-MCP-02 | MCP registration includes `allowed_roles`; unauthorized roles never receive tool schemas. |
| FR-MCP-03 | MCP/tool failure: degrade that tool, surface error; do not escalate privileges. |

### 6.9 Agents — FR-AGT

| ID | Requirement |
| --- | --- |
| FR-AGT-01 | Agents implemented with **LangGraph + LangChain**. |
| FR-AGT-02 | Graph includes nodes for: authz/OBO, retrieve, memory read/write, guardrails/PII, generate, cite. |
| FR-AGT-03 | Checkpointing uses a per-cloud store; checkpoints are keyed by `(app, user_id, thread_id)`. |
| FR-AGT-04 | CopilotKit binds to the agent HTTP/SSE API with the user token forwarded for OBO. |

---

## 7. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-CFG-01 | **All secrets** from cloud-native vaults (Azure Key Vault, GCP Secret Manager, AWS Secrets Manager). |
| NFR-CFG-02 | **All non-secret config** via `.env` (mandatory pattern). Secrets must not be committed in `.env`; local dev may reference vault or a vault-injected env file excluded from git. |
| NFR-CFG-03 | If the same key appears in vault and env, **vault wins**. |
| NFR-CFG-04 | Missing required `.env` keys → **fail fast** at start with named keys. |
| NFR-OPS-01 | Scripts: `start`, `stop`, `kill`, `pause`, `resume`, `teardown` under each of `common`, `azure`, `gcp`, `aws` as applicable. |
| NFR-OPS-02 | `stop` = graceful drain; `kill` = force abort; `pause`/`resume` = **agent/graph** workers only (not full infra); `teardown` removes stack resources with documented orphan retry. |
| NFR-OPS-03 | `start` is idempotent if the stack is already healthy. |
| NFR-OPS-04 | `seed_data.sh` loads sample docs, ontology stubs, KB ACL grants, policy–role maps, and sample API fixtures. Idempotent. |
| NFR-SEC-01 | No god-mode path around OBO for user queries. |
| NFR-OBS-01 | Structured logs with `user_id`, `role`, `thread_id`, `cloud`; never log raw secrets or unredacted PII. |
| NFR-COST-01 | Default to **free** OpenRouter models and **free-tier** cloud services; document quotas and degradation (throttle/queue; no silent paid upgrade). |
| NFR-DOC-01 | Per target (`common`, `azure`, `gcp`, `aws`): landing page, architecture, BOM, data-flow diagram, deployment architecture. |

---

## 8. Tech constraints and defaults

| Area | Choice |
| --- | --- |
| Chat UI | CopilotKit |
| Extra UI | React + Vite |
| Ports | **One app process set** — UI `5776`, sample APIs `5786`, agent `5787` (§8.1) |
| Cloud selection | `CLOUD_TARGET=local\|azure\|gcp\|aws` swaps backends; same UI/API |
| Agents | LangGraph, LangChain |
| Inference / embeddings | OpenRouter **free** models (pin IDs in `.env`) |
| Cloud services | Cloud-specific **free** defaults via provider adapters |
| Identity | Keycloak + Ping; OBO for downstream access |
| IaC / deploy | Terraform + Helm, segregated by cloud |
| Secrets | Cloud-native vaults |
| Config | `.env` for non-secrets |

### 8.1 Ports and cloud target

**One deployment of the app** serves all clouds. You do **not** run separate UIs per cloud on different ports. Set `CLOUD_TARGET` so vault, search, and memory adapters bind to that cloud’s native services (with local file fallback when cloud resources are unset).

| Port | Service | Notes |
| --- | --- | --- |
| `5776` | Chat UI | `CHAT_UI_PORT` |
| `5786` | Sample RBAC APIs | `SAMPLE_API_PORT` |
| `5787` | Agent API | `AGENT_API_PORT` |
| `5788` | Keycloak (optional) | `KEYCLOAK_PORT` |

| `CLOUD_TARGET` | Effect |
| --- | --- |
| `local` | File index + env secrets (default for laptop) |
| `azure` | Key Vault + Azure AI Search from Terraform → `azure/.generated/env` / Helm; else azure-dev-fallback |
| `gcp` | Secret Manager (+ Vertex search TBD); else gcp-dev-fallback |
| `aws` | Secrets Manager (+ OpenSearch TBD); else aws-dev-fallback |

IaC under `azure/`, `gcp/`, `aws/` still provisions **independent** cloud resources; the running app points at one target at a time via config.

### Cloud capability matrix (fill during implementation)

| Capability | Common | Azure (free default) | GCP (free default) | AWS (free default) |
| --- | --- | --- | --- | --- |
| Identity federation | Keycloak + Ping | TBD wiring | TBD wiring | TBD wiring |
| Vault | — | Key Vault | Secret Manager | Secrets Manager |
| Agent memory store | abstraction | TBD free tier | TBD free tier | TBD free tier |
| Search / vector | abstraction | TBD (e.g. AI Search free) | TBD | TBD |
| Safety / PII | middleware + optional native | TBD | TBD | TBD |
| MCP | optional adapters | TBD | TBD | TBD |
| Helm / Terraform | shared modules | `azure/` | `gcp/` | `aws/` |

---

## 9. Repository layout (normative)

```
/
  common/           # shared scripts, charts modules, app contracts, seed helpers
  azure/            # Terraform, Helm, start|stop|kill|pause|resume|teardown, docs landing
  gcp/
  aws/
  apps/
    chat-ui/        # CopilotKit + React/Vite
    agent-api/      # LangGraph/LangChain service
    sample-apis/    # role-based sample APIs
  docs/
    requirements.md
    spec.md
  scripts/
    seed_data.sh    # sample docs + ACL + policy maps (idempotent)
```

Exact package names may vary; segregation of **common / azure / gcp / aws** for scripts, Terraform, and Helm is mandatory.

---

## 10. Seed data

- **Allowed:** sample documents, sample policy docs, sample KB ACL entries, sample API fixtures — loaded **only** through `scripts/seed_data.sh` (or cloud-wrapped equivalents).
- **Not allowed:** ad-hoc temp databases, undocumented mock IdP bypasses, or hardcoded fake tokens in the agent path.
- Seed script must:
  1. Create/update Engineer and Manager role mappings in Keycloak/Ping (or document manual IdP steps if admin API unavailable).
  2. Upload sample docs into each cloud’s native index when that stack is targeted.
  3. Apply KB grants (role + user ID) and policy–role maps.
  4. Be idempotent and safe to re-run.

---

## 11. Data flow (happy path)

1. User selects Engineer or Manager → authenticates via Keycloak/Ping.
2. Chat sends message + access token to agent API.
3. Agent validates token → **OBO** exchange for KB/search, sample APIs, memory, MCP as needed.
4. Guardrails + PII on input.
5. Memory read (user/app scope) + ACL-filtered retrieval + optional ontology hints.
6. Generate answer with citations; guardrails + PII on output.
7. Memory write for the turn; stream to CopilotKit UI with references.

---

## 12. Acceptance criteria

| ID | Criterion |
| --- | --- |
| AC1 | Engineer and Manager can log in via Keycloak/Ping; UI switch resets session. |
| AC1a | Primary chat UI listens on **5776** by default; additional UIs use **5777+** per §8.1. |
| AC2 | OBO used for KB/search and sample API calls; removing OBO breaks access (proven by test). |
| AC3 | Policy docs visible only to mapped roles. |
| AC4 | Skills, agents, MCP tools denied for roles not in `allowed_roles`. |
| AC5 | KB access enforced with **role and user ID** controls; cross-user leakage tests pass. |
| AC6 | Answers to knowledge questions include references; empty ACL-filtered retrieval refuses. |
| AC7 | Memory types persist and recall under app/user scope on each cloud stack. |
| AC8 | PII redaction and guardrails active on the default path. |
| AC9 | Eval suite runs against seed data; results published in CI artifacts. |
| AC10 | `seed_data.sh` loads sample docs/ACLs idempotently. |
| AC11 | Lifecycle scripts work per cloud; teardown leaves no undocumented billable leftovers on free tier. |
| AC12 | Docs/landing pages + architecture, BOM, data-flow, deployment diagrams exist for common + three clouds. |
| AC13 | Secrets resolved from vaults; `.env` holds non-secret config only in deployed profiles. |

---

## 13. Decisions log

| Decision | Choice | Source |
| --- | --- | --- |
| MVP clouds | Azure, GCP, AWS (all) | Stakeholder |
| Topology | Three independent stacks | Stakeholder |
| Cross-cloud data plane | Resources stay **native per cloud**; no shared multi-cloud store | Stakeholder |
| Demo roles | Engineer, Manager | Stakeholder |
| AuthZ | OBO required | Stakeholder |
| IdP | Keycloak + Ping | Stakeholder |
| Sample APIs | Role-based sample APIs required | Stakeholder |
| KB ACL | Role **and** user-level control | Stakeholder |
| Policy / skills / agents / MCP | Role-mapped | Stakeholder |
| Seed data | Sample docs OK via `seed_data.sh` only | Stakeholder |
| UI / agent stack | CopilotKit, React/Vite, LangGraph/LangChain | Requirements |
| Ports / cloud switch | Single UI:5776; `CLOUD_TARGET` selects azure/gcp/aws backends | Stakeholder |
| Models | OpenRouter free | Requirements |

---

## 14. Open items (implementation fill-in)

These do not block the spec shape; owners must resolve during build and update the cloud matrix (§8):

1. Pin exact OpenRouter free **chat** and **embedding** model IDs.
2. Choose free-tier **memory** and **search/vector** products per cloud.
3. Detail Keycloak ↔ Ping federation and OBO client registrations per sample API audience.
4. Finalize PII detector packaging per cloud.
5. Diagram tooling (Mermaid in-repo default unless otherwise chosen).
6. Whether KB `grant_mode` default stays `union` after security review.

---

## 15. Traceability to requirements

| Requirement theme | Spec sections |
| --- | --- |
| Multi-cloud memory & knowledge | §§1–2, 6.1–6.4, 8 |
| Enterprise context, ontology, RAG | §§6.2–6.4 |
| Chatbot, CopilotKit, dual users | §§3, 6.5 |
| PII, guardrails, evals, grounding | §§6.4, 6.6–6.7 |
| RBAC / OBO / role & user ACL | §§5, 6.8 |
| MCP | §6.8 |
| Free models & free cloud defaults | §§7–8 |
| Vault + `.env`, lifecycle scripts | §7 |
| Segregated Terraform/Helm/docs | §§7–9, AC12 |
