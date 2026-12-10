#!/usr/bin/env python3
"""Create or reuse Vertex AI Agent Engine Memory Bank (Foundry / AgentCore analogue)."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import google.auth
import google.auth.transport.requests
import httpx

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "gcp" / ".generated" / "env"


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


def _headers(project: str) -> dict[str, str]:
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    return {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json; charset=utf-8",
        "x-goog-user-project": project,
    }


def _wait_op(client: httpx.Client, base: str, headers: dict[str, str], op_name: str) -> dict:
    deadline = time.time() + 180
    while time.time() < deadline:
        r = client.get(f"{base}/{op_name}", headers=headers)
        r.raise_for_status()
        data = r.json()
        if data.get("done"):
            if data.get("error"):
                raise RuntimeError(data["error"])
            return data
        time.sleep(2)
    raise RuntimeError(f"timeout waiting for {op_name}")


def main() -> int:
    _load_dotenv()
    project = os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT") or ""
    location = os.environ.get("GCP_LOCATION") or os.environ.get("GCP_REGION") or "us-central1"
    display = os.environ.get("GCP_MEMORY_BANK_ENGINE_NAME") or "agent-context-memory"
    existing = (os.environ.get("GCP_MEMORY_BANK_ENGINE_ID") or "").strip()
    if not project:
        print("[memory-bank] GCP_PROJECT required", file=sys.stderr)
        return 1

    base = f"https://{location}-aiplatform.googleapis.com/v1beta1"
    parent = f"projects/{project}/locations/{location}/reasoningEngines"
    headers = _headers(project)

    with httpx.Client(timeout=60.0) as client:
        if existing:
            print(f"[memory-bank] using GCP_MEMORY_BANK_ENGINE_ID={existing}")
            _upsert_gen(
                GCP_MEMORY_BANK_ENGINE_ID=existing,
                GCP_MEMORY_BANK_ENGINE_NAME=display,
                GCP_LOCATION=location,
            )
            return 0

        # Reuse by display name
        listed = client.get(f"{base}/{parent}", headers=headers)
        if listed.status_code < 400:
            for eng in listed.json().get("reasoningEngines") or []:
                if (eng.get("displayName") or "") == display:
                    eid = (eng.get("name") or "").rsplit("/", 1)[-1]
                    print(f"[memory-bank] reusing {eid}")
                    _upsert_gen(
                        GCP_MEMORY_BANK_ENGINE_ID=eid,
                        GCP_MEMORY_BANK_ENGINE_NAME=display,
                        GCP_LOCATION=location,
                    )
                    return 0

        print(f"[memory-bank] create Reasoning Engine displayName={display}")
        create = client.post(
            f"{base}/{parent}",
            headers=headers,
            json={"displayName": display, "description": "Agent Context Memory Bank"},
        )
        if create.status_code >= 400:
            print(create.text[:800], file=sys.stderr)
            return 1
        op = create.json()
        result = _wait_op(client, base, headers, op["name"])
        eng = result.get("response") or {}
        name = eng.get("name") or ""
        eid = name.rsplit("/", 1)[-1]
        if not eid:
            print(json.dumps(result)[:800], file=sys.stderr)
            return 1
        print(f"[memory-bank] created {eid}")
        _upsert_gen(
            GCP_MEMORY_BANK_ENGINE_ID=eid,
            GCP_MEMORY_BANK_ENGINE_NAME=display,
            GCP_LOCATION=location,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
