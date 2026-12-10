#!/usr/bin/env python3
"""Create Amazon Bedrock AgentCore Memory (Azure Foundry Memory analogue)."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "aws" / ".generated" / "env"


def _load_dotenv() -> None:
    for p in (ROOT / ".env", GEN):
        if not p.is_file():
            continue
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :]
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _upsert_gen(**kwargs: str) -> None:
    GEN.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, str] = {}
    if GEN.is_file():
        for line in GEN.read_text().splitlines():
            if line.startswith("export ") and "=" in line:
                k, v = line[len("export ") :].split("=", 1)
                existing[k] = v
    existing.update(kwargs)
    GEN.write_text("".join(f"export {k}={v}\n" for k, v in existing.items()))


def main() -> int:
    _load_dotenv()
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    name = os.environ.get("AWS_AGENTCORE_MEMORY_NAME", "agent_context_memory")
    # Strategy APIs prefer underscore names
    name = name.replace("-", "_")
    existing = (os.environ.get("AWS_AGENTCORE_MEMORY_ID") or "").strip()
    ctrl = boto3.client("bedrock-agentcore-control", region_name=region)

    if existing:
        print(f"[agentcore-memory] using AWS_AGENTCORE_MEMORY_ID={existing}")
        _upsert_gen(AWS_AGENTCORE_MEMORY_ID=existing, AWS_AGENTCORE_MEMORY_NAME=name)
        return 0

    try:
        resp = ctrl.list_memories(maxResults=50)
        for m in resp.get("memories") or resp.get("memorySummaries") or []:
            mid = m.get("id") or m.get("memoryId") or ""
            if (m.get("name") or "") == name:
                print(f"[agentcore-memory] reusing {mid}")
                _upsert_gen(AWS_AGENTCORE_MEMORY_ID=mid, AWS_AGENTCORE_MEMORY_NAME=name)
                return 0
    except ClientError as e:
        print(f"[agentcore-memory] list_memories note: {e}")

    print(f"[agentcore-memory] create_memory name={name} region={region}")
    try:
        resp = ctrl.create_memory(
            name=name,
            description="Agent Context: short-term events + semantic/preference/summary strategies",
            eventExpiryDuration=30,
            memoryStrategies=[
                {
                    "semanticMemoryStrategy": {
                        "name": "factual_semantic",
                        "namespaces": ["/agent-context/{actorId}/factual/"],
                    }
                },
                {
                    "userPreferenceMemoryStrategy": {
                        "name": "user_preferences",
                        "namespaces": ["/agent-context/{actorId}/preferences/"],
                    }
                },
                {
                    "summaryMemoryStrategy": {
                        "name": "session_summaries",
                        "namespaces": ["/agent-context/{actorId}/summaries/{sessionId}/"],
                    }
                },
            ],
        )
    except ClientError as e:
        print(f"[agentcore-memory] create_memory failed: {e}", file=sys.stderr)
        print(json.dumps(getattr(e, "response", {}), default=str)[:1000], file=sys.stderr)
        return 1

    mem = resp.get("memory") or resp
    memory_id = mem.get("id") or mem.get("memoryId")
    if not memory_id:
        print(json.dumps(resp, default=str)[:800], file=sys.stderr)
        return 1

    print(f"[agentcore-memory] created {memory_id}; waiting for ACTIVE…")
    for _ in range(60):
        try:
            g = ctrl.get_memory(memoryId=memory_id)
            body = g.get("memory") or g
            status = body.get("status") or body.get("memoryStatus")
            print(f"  status={status}")
            if str(status).upper() in ("ACTIVE", "AVAILABLE"):
                break
        except ClientError as e:
            print(f"  get_memory: {e}")
        time.sleep(5)

    _upsert_gen(AWS_AGENTCORE_MEMORY_ID=memory_id, AWS_AGENTCORE_MEMORY_NAME=name)
    print(f"[agentcore-memory] ok id={memory_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
