#!/usr/bin/env python3
"""Create Agent Search data store + search app and ingest seed (Foundry IQ analogue)."""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from google.api_core.client_options import ClientOptions
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud import storage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "shared"))

from agent_context.index import build_index  # noqa: E402
from agent_context.settings import get_settings  # noqa: E402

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


def _opts(location: str) -> ClientOptions | None:
    if location == "global":
        return None
    return ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")


def _safe_id(raw: str) -> str:
    s = re.sub(r"[^a-z0-9-]", "-", raw.lower())
    s = re.sub(r"-+", "-", s).strip("-")
    return (s or "agent-context")[:63]


def main() -> int:
    _load_dotenv()
    project = os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT") or ""
    location = os.environ.get("GCP_AGENT_SEARCH_LOCATION") or "global"
    prefix = os.environ.get("GCP_SECRETS_PREFIX") or "agentctx"
    data_store_id = os.environ.get("GCP_AGENT_SEARCH_DATA_STORE_ID") or _safe_id(
        f"{prefix}-kb"
    )
    engine_id = os.environ.get("GCP_AGENT_SEARCH_ENGINE_ID") or _safe_id(f"{prefix}-search")
    bucket = os.environ.get("GCP_GCS_KNOWLEDGE_BUCKET") or ""
    if not project:
        print("[agent-search] GCP_PROJECT required", file=sys.stderr)
        return 1

    opts = _opts(location)
    ds_client = discoveryengine.DataStoreServiceClient(client_options=opts)
    eng_client = discoveryengine.EngineServiceClient(client_options=opts)
    doc_client = discoveryengine.DocumentServiceClient(client_options=opts)

    collection = ds_client.collection_path(
        project=project, location=location, collection="default_collection"
    )

    # --- Data store ---
    existing_ds = (
        f"projects/{project}/locations/{location}/collections/default_collection/"
        f"dataStores/{data_store_id}"
    )
    try:
        ds_client.get_data_store(name=existing_ds)
        print(f"[agent-search] reusing data store {data_store_id}")
    except Exception:
        print(f"[agent-search] creating data store {data_store_id}")
        op = ds_client.create_data_store(
            request=discoveryengine.CreateDataStoreRequest(
                parent=collection,
                data_store_id=data_store_id,
                data_store=discoveryengine.DataStore(
                    display_name="Agent Context Knowledge",
                    industry_vertical=discoveryengine.IndustryVertical.GENERIC,
                    solution_types=[discoveryengine.SolutionType.SOLUTION_TYPE_SEARCH],
                    content_config=discoveryengine.DataStore.ContentConfig.CONTENT_REQUIRED,
                ),
            )
        )
        op.result(timeout=600)
        print("[agent-search] data store ready")

    # --- Search engine (app) ---
    existing_eng = (
        f"projects/{project}/locations/{location}/collections/default_collection/"
        f"engines/{engine_id}"
    )
    try:
        eng_client.get_engine(name=existing_eng)
        print(f"[agent-search] reusing engine {engine_id}")
    except Exception:
        print(f"[agent-search] creating search engine {engine_id}")
        op = eng_client.create_engine(
            request=discoveryengine.CreateEngineRequest(
                parent=collection,
                engine_id=engine_id,
                engine=discoveryengine.Engine(
                    display_name="Agent Context Search",
                    solution_type=discoveryengine.SolutionType.SOLUTION_TYPE_SEARCH,
                    search_engine_config=discoveryengine.Engine.SearchEngineConfig(
                        search_tier=discoveryengine.SearchTier.SEARCH_TIER_STANDARD,
                    ),
                    data_store_ids=[data_store_id],
                ),
            )
        )
        op.result(timeout=600)
        print("[agent-search] engine ready")

    # --- Seed → GCS + ImportDocuments (indexes content reliably) ---
    settings = get_settings()
    rows = build_index(settings, redact_ingest=True)
    print(f"[agent-search] ingesting {len(rows)} seed chunks…")

    if not bucket:
        print("[agent-search] GCP_GCS_KNOWLEDGE_BUCKET required for Agent Search ingest", file=sys.stderr)
        return 1

    gcs = storage.Client(project=project)
    b = gcs.bucket(bucket)
    for row in rows:
        path = f"agent-search/{row['kb_or_policy_id']}/{row['chunk_id']}.txt"
        b.blob(path).upload_from_string(row.get("text") or "", content_type="text/plain")
    print(f"[agent-search] uploaded texts to gs://{bucket}/agent-search/")

    branch = doc_client.branch_path(
        project=project,
        location=location,
        data_store=data_store_id,
        branch="default_branch",
    )

    print("[agent-search] ImportDocuments from GCS…")
    op = doc_client.import_documents(
        request=discoveryengine.ImportDocumentsRequest(
            parent=branch,
            gcs_source=discoveryengine.GcsSource(
                input_uris=[f"gs://{bucket}/agent-search/*/*.txt"],
                data_schema="content",
            ),
            reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
        )
    )
    result = op.result(timeout=900)
    print(f"[agent-search] import finished: {result}")
    time.sleep(5)

    _upsert_gen(
        GCP_AGENT_SEARCH_LOCATION=location,
        GCP_AGENT_SEARCH_DATA_STORE_ID=data_store_id,
        GCP_AGENT_SEARCH_ENGINE_ID=engine_id,
        GCP_KNOWLEDGE_BACKEND="agent-search",
    )
    print(
        f"[agent-search] done data_store={data_store_id} engine={engine_id} "
        f"backend=agent-search"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
