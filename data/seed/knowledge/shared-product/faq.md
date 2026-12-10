# Shared Product FAQ

**KB:** kb-shared-product  
**Access:** Engineer and Manager roles

## What is Agent Context Platform?

A multi-cloud agent that combines memory, enterprise context, and RAG with OBO-based RBAC.

## Which clouds?

Azure, GCP, and AWS as independent stacks. Local mode uses file-backed index + Keycloak.

## Who can see what?

- Shared FAQ: both roles
- Runbooks: engineers (and manager-001 by user grant)
- Finance/HR: managers only
- Private engineer notes: engineer-001 only

## Default UI port

Chat UI listens on **5776**.
