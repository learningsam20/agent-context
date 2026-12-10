# Data flow — common

Same contract as Azure; adapters swap with `CLOUD_TARGET`.

1. Authenticate → Bearer token  
2. OBO + ACL + PII/guardrails  
3. Gather memory + knowledge candidates  
4. LLM intent plan → act on selected tools/skills  
5. Grounded answer + `sources` + LangSmith traces  
6. Write short-term + episodic memory  

Azure sequence diagram: [`azure/docs/data-flow.md`](../../azure/docs/data-flow.md).
