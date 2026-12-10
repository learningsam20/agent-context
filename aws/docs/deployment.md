# Deployment — AWS AgentCore

```bash
aws sts get-caller-identity
./aws/scripts/provision.sh   # Terraform + AgentCore Memory + AOSS seed index
./aws/scripts/start.sh       # CLOUD_TARGET=aws, requires aws/.generated/env
```

| Artifact | Path |
| --- | --- |
| Terraform | `aws/terraform/` |
| Generated env | `aws/.generated/env` (gitignored) |
| Embed presets | `data/presets/embed_presets.json` |
| Helm chart | `aws/helm/` |
| Diagrams | `assets/aws/diagrams/` |
| Demo media | `assets/aws/demo/` |
| Destroy | `./aws/scripts/destroy.sh` |

Local ports stay the same (`:5776` / `:5787` / `:5786`). Only vault / knowledge / memory backends switch.

Knowledge defaults to **AOSS + embed presets** (`AWS_KNOWLEDGE_BACKEND=aoss-openrouter`). After Bedrock embed RPM is available, run `./aws/scripts/setup-bedrock-kb.sh` and set `AWS_KNOWLEDGE_BACKEND=bedrock-kb`.
