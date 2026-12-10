# Common — landing

Shared contracts, scripts, Keycloak compose, and ACL/seed tooling for all clouds.

- Lifecycle: `common/scripts/{start,stop,kill,pause,resume,teardown}.sh`
- Seed: `scripts/seed_data.sh`
- Identity: Keycloak (local) + Ping federation (see `common/docs/ping-federation.md`)
- Ports: UI `5776+`, APIs `5786+`

## Architecture (local)

```mermaid
flowchart LR
  UI[Chat UI :5776] --> Agent[Agent API :5787]
  Agent --> OBO[OBO exchange]
  OBO --> Sample[Sample APIs :5786]
  Agent --> Index[ACL-filtered index]
  Agent --> Mem[Memory store]
```
