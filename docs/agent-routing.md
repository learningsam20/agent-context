# Agent routing design (intent-first)

## Problem with the old approach

Hardcoded phrase lists (`_is_memory_question`, `_tools_relevant`) forced brittle routing:

- Memory only fired on specific English phrasings
- Tools were ambient-fetched then often omitted from sources
- Skills were ACL-listed but never planned or executed
- Knowledge became the default sink for almost every turn

That fights FR-AGT-02 (authz → retrieve → memory → generate → cite) and G3–G5 (memory types + role-gated skills/tools).

## Proposed / implemented design

```text
User message
    │
    ▼
Auth / OBO / ACL / PII / guardrails
    │
    ▼
Gather candidates (always, ACL-filtered)
  • Memory read (short-term, episodic, long-term, factual, procedural)
  • Knowledge retrieve (policies + KBs)
  • Skill catalog (role-allowed)
  • Tool catalog (role-allowed sample APIs)
    │
    ▼
Plan (LLM JSON intent — no keyword router)
  {
    intent, use_memory, memory_types[],
    use_knowledge, tools[], skills[], primary
  }
    │
    ▼
Act (only what the plan selected)
  • Fetch selected tools
  • Run selected skills (thin helpers over tools/KB)
    │
    ▼
Generate grounded answer from selected evidence only
    │
    ▼
Cite → sources.kinds ∈ {memory, knowledge, tools, skills}
    │
    ▼
Memory write (short-term last_turn + episodic last_question)
```

### Principles

1. **Intent over keywords** — the planner model decides fulfillment path from candidate context.
2. **Gather broadly, act narrowly** — candidates are always collected; only planned items are executed/cited.
3. **Provenance honesty** — Sources panel shows what the plan used, not ambient fetches.
4. **RBAC stays outside the model** — skills/tools/KBs are pre-filtered; the planner cannot select denied IDs.
5. **Memory continuity** — every successful turn writes short-term + episodic so later intent can recall without magic phrases.

### Primary values

| `primary` | Meaning |
| --- | --- |
| `memory` | Answer from stored memories |
| `knowledge` | Answer from RAG/policy chunks |
| `tools` | Answer from live sample APIs |
| `skills` | Answer driven by a skill helper |
| `mixed` | Combination |
| `none` | Nothing usable after ACL → refuse |

## Non-goals (v1)

- Full LangGraph tool-calling loops / multi-hop agents
- Free-form skill code execution
- Cross-user memory
