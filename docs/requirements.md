Need to build an AI agent that can connect allow me to leverage memory and knowledge sources across the hyperscalers

- Should support leveraging cloud native agent memory for long, short, episodic, factual, procedural types of memories, which should be app, user based
- Should be able to leverage cloud native enterprise context
- Should support ontology, document ingestion 
- Should support RAG on the cloud native AI search indexes/vector stores
- Should support a chatbot that leverages both the context, knowledge and answer the queries
- Should support PII redaction
- Should support guardrails
- Should have evals to assess the efficacy
- Should support RBAC on the knowledge based on the logged in user
- Should support grounded responses and references in the output
- Leverage cloud native MCPs for this if need be

Build a copilotkit based chatbot app that allows selecting two different users with different roles and accesses
If additional ui is needed, build it in react, vite
Agents in langgraph, langchain
Use openrouter/free models for inference, embedding
Use cloud specific free services as the default
Use native login with default crefential
Must seggregate common, azure, gcp, aws specific scripts, teraform, helm
Must have a good documentation and a landing page for each of these
Use all secrets from cloud native vaults
Include all config driven by .env mandatorilty
Build start, stop, kill, pause, resume, teardown scripts
Use OBO
Include architecture, bill of material, data flow diagram, deployment arch for all the thee