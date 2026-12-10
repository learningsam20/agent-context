#!/usr/bin/env python3
"""Create Bedrock Knowledge Base + S3 data source and ingest seed (Azure Foundry IQ analogue)."""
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
SEED = ROOT / "data" / "seed"

INDEX_NAME = "bedrock-knowledge-base-default-index"
VECTOR_FIELD = "bedrock-knowledge-base-default-vector"
# amazon.titan-embed-text-v2:0 default output dimension
VECTOR_DIM = 1024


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


def _kb_id_for_path(rel: Path) -> str:
    parts = rel.as_posix()
    mapping = [
        ("knowledge/eng-runbooks", "kb-eng-runbooks"),
        ("knowledge/eng-private", "kb-eng-private-notes"),
        ("knowledge/mgr-finance", "kb-mgr-finance"),
        ("knowledge/mgr-hr", "kb-mgr-only-hr"),
        ("knowledge/shared-product", "kb-shared-product"),
        ("knowledge/dual-grant", "kb-dual-grant-demo"),
        ("policies/oncall", "pol-oncall"),
        ("policies/budget", "pol-budget"),
        ("policies/change-management", "pol-change-mgmt"),
        ("policies/code-of-conduct", "pol-code-of-conduct"),
        ("policies/hiring", "pol-hiring"),
        ("policies/secret-handling", "pol-secret-handling"),
    ]
    for prefix, kid in mapping:
        if parts.startswith(prefix) or f"/{prefix}" in f"/{parts}":
            return kid
    # filename heuristics for policies/
    name = rel.name.lower()
    if "oncall" in name:
        return "pol-oncall"
    if "budget" in name:
        return "pol-budget"
    if "change" in name:
        return "pol-change-mgmt"
    if "conduct" in name:
        return "pol-code-of-conduct"
    if "hiring" in name:
        return "pol-hiring"
    if "secret" in name:
        return "pol-secret-handling"
    return "kb-shared-product"


def _aoss_endpoint(session: boto3.Session, region: str, collection_arn: str) -> str:
    """Resolve OpenSearch Serverless collection HTTPS endpoint."""
    env_ep = (os.environ.get("AWS_AOSS_COLLECTION_ENDPOINT") or "").strip().rstrip("/")
    if env_ep:
        return env_ep if env_ep.startswith("http") else f"https://{env_ep}"
    coll_id = collection_arn.rsplit("/", 1)[-1]
    aoss = session.client("opensearchserverless", region_name=region)
    resp = aoss.batch_get_collection(ids=[coll_id])
    details = resp.get("collectionDetails") or []
    if not details:
        raise RuntimeError(f"AOSS collection not found: {collection_arn}")
    ep = details[0].get("collectionEndpoint") or ""
    if not ep:
        raise RuntimeError(f"AOSS collection has no endpoint yet: {collection_arn}")
    return ep.rstrip("/")


def _ensure_aoss_vector_index(session: boto3.Session, region: str, collection_arn: str) -> None:
    """Create the Bedrock-compatible knn vector index on AOSS (must exist before CreateKnowledgeBase)."""
    try:
        from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection
    except ImportError as e:
        raise RuntimeError(
            "opensearch-py required for AOSS index setup; "
            "pip install opensearch-py requests-aws4auth"
        ) from e

    endpoint = _aoss_endpoint(session, region, collection_arn)
    host = endpoint.replace("https://", "").replace("http://", "").split("/")[0]
    print(f"[bedrock-kb] ensuring AOSS index {INDEX_NAME} at {endpoint}")

    creds = session.get_credentials()
    if creds is None:
        raise RuntimeError("No AWS credentials available for AOSS request")
    auth = AWSV4SignerAuth(creds, region, "aoss")
    client = OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=60,
    )

    if client.indices.exists(index=INDEX_NAME):
        print("[bedrock-kb] AOSS index already exists")
        return

    body = {
        "settings": {"index": {"knn": True, "knn.algo_param.ef_search": 512}},
        "mappings": {
            "properties": {
                VECTOR_FIELD: {
                    "type": "knn_vector",
                    "dimension": VECTOR_DIM,
                    "method": {
                        "name": "hnsw",
                        "engine": "faiss",
                        "space_type": "l2",
                        "parameters": {"ef_construction": 512, "m": 16},
                    },
                },
                "AMAZON_BEDROCK_TEXT_CHUNK": {"type": "text", "index": True},
                "AMAZON_BEDROCK_METADATA": {"type": "text", "index": False},
                "id": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
                "x-amz-bedrock-kb-data-source-id": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
                "x-amz-bedrock-kb-source-uri": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
                "x-amz-bedrock-kb-document-page-number": {"type": "long"},
                "kb_or_policy_id": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
            }
        },
    }
    last_err = ""
    for attempt in range(12):
        try:
            client.indices.create(index=INDEX_NAME, body=body)
            print(f"[bedrock-kb] created AOSS index {INDEX_NAME}")
            time.sleep(5)
            return
        except Exception as e:
            msg = str(e)
            if "resource_already_exists" in msg or "already_exists" in msg.lower():
                print("[bedrock-kb] AOSS index already exists")
                return
            last_err = msg
            print(f"[bedrock-kb] create index attempt {attempt + 1}/12 → {last_err[:400]}")
            time.sleep(10)
    raise RuntimeError(f"Failed to create AOSS vector index: {last_err}")


def _upload_seed(s3, bucket: str) -> int:
    n = 0
    if not SEED.is_dir():
        print(f"[bedrock-kb] seed dir missing: {SEED}", file=sys.stderr)
        return 0
    for path in SEED.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".md", ".txt", ".json", ".yaml", ".yml"}:
            continue
        if path.name.endswith(".metadata.json"):
            continue
        rel = path.relative_to(SEED)
        key = f"seed/{rel.as_posix()}"
        s3.upload_file(str(path), bucket, key)
        kb_id = _kb_id_for_path(rel)
        meta = {
            "metadataAttributes": {
                "kb_or_policy_id": kb_id,
                "source_path": rel.as_posix(),
            }
        }
        meta_key = f"{key}.metadata.json"
        s3.put_object(
            Bucket=bucket,
            Key=meta_key,
            Body=json.dumps(meta).encode("utf-8"),
            ContentType="application/json",
        )
        n += 1
    print(f"[bedrock-kb] uploaded {n} seed files (+ metadata) to s3://{bucket}/seed/")
    return n


def main() -> int:
    _load_dotenv()
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    bucket = os.environ.get("AWS_S3_KNOWLEDGE_BUCKET") or ""
    role_arn = os.environ.get("AWS_BEDROCK_KB_ROLE_ARN") or ""
    collection_arn = os.environ.get("AWS_AOSS_COLLECTION_ARN") or ""
    kb_name = os.environ.get("AWS_BEDROCK_KB_NAME", "agent-context-kb")
    emb_model = os.environ.get(
        "AWS_BEDROCK_EMBED_MODEL_ARN",
        f"arn:aws:bedrock:{region}::foundation-model/amazon.titan-embed-text-v2:0",
    )
    existing_kb = (os.environ.get("AWS_BEDROCK_KB_ID") or "").strip()

    if not bucket or not role_arn or not collection_arn:
        print(
            "[bedrock-kb] AWS_S3_KNOWLEDGE_BUCKET, AWS_BEDROCK_KB_ROLE_ARN, AWS_AOSS_COLLECTION_ARN required",
            file=sys.stderr,
        )
        return 1

    session = boto3.Session(region_name=region)
    s3 = session.client("s3")
    br = session.client("bedrock-agent")

    _upload_seed(s3, bucket)

    try:
        endpoint = _aoss_endpoint(session, region, collection_arn)
        _upsert_gen(AWS_AOSS_COLLECTION_ENDPOINT=endpoint)
        _ensure_aoss_vector_index(session, region, collection_arn)
    except Exception as e:
        print(f"[bedrock-kb] AOSS index setup failed: {e}", file=sys.stderr)
        return 1

    if existing_kb:
        print(f"[bedrock-kb] using existing AWS_BEDROCK_KB_ID={existing_kb}")
        kb_id = existing_kb
    else:
        # Reuse by name
        kb_id = ""
        try:
            for page in br.get_paginator("list_knowledge_bases").paginate():
                for s in page.get("knowledgeBaseSummaries") or []:
                    if s.get("name") == kb_name:
                        kb_id = s["knowledgeBaseId"]
                        print(f"[bedrock-kb] reusing KB {kb_id}")
                        break
                if kb_id:
                    break
        except ClientError as e:
            print(f"[bedrock-kb] list_knowledge_bases: {e}")

        if not kb_id:
            print(f"[bedrock-kb] create_knowledge_base name={kb_name}")
            # AOSS vector index must exist — Bedrock can create when configured
            try:
                resp = br.create_knowledge_base(
                    name=kb_name,
                    description="Agent Context ACL-tagged policies + KBs (Foundry IQ analogue)",
                    roleArn=role_arn,
                    knowledgeBaseConfiguration={
                        "type": "VECTOR",
                        "vectorKnowledgeBaseConfiguration": {
                            "embeddingModelArn": emb_model,
                        },
                    },
                    storageConfiguration={
                        "type": "OPENSEARCH_SERVERLESS",
                        "opensearchServerlessConfiguration": {
                            "collectionArn": collection_arn,
                            "vectorIndexName": INDEX_NAME,
                            "fieldMapping": {
                                "vectorField": VECTOR_FIELD,
                                "textField": "AMAZON_BEDROCK_TEXT_CHUNK",
                                "metadataField": "AMAZON_BEDROCK_METADATA",
                            },
                        },
                    },
                )
                kb_id = resp["knowledgeBase"]["knowledgeBaseId"]
            except ClientError as e:
                print(f"[bedrock-kb] create_knowledge_base failed: {e}", file=sys.stderr)
                print(
                    "[bedrock-kb] Tip: AOSS index may need a few minutes after collection create; "
                    "or create the vector index once via console, then re-run.",
                    file=sys.stderr,
                )
                print(json.dumps(getattr(e, "response", {}), default=str)[:1200], file=sys.stderr)
                return 1
            print(f"[bedrock-kb] created KB {kb_id}; waiting ACTIVE…")
            for _ in range(40):
                g = br.get_knowledge_base(knowledgeBaseId=kb_id)
                status = g["knowledgeBase"].get("status")
                print(f"  status={status}")
                if status == "ACTIVE":
                    break
                if status == "FAILED":
                    return 1
                time.sleep(5)

    # Data source
    ds_id = (os.environ.get("AWS_BEDROCK_DS_ID") or "").strip()
    if not ds_id:
        try:
            dss = br.list_data_sources(knowledgeBaseId=kb_id).get("dataSourceSummaries") or []
            for d in dss:
                if d.get("name") == "agent-context-seed":
                    ds_id = d["dataSourceId"]
                    break
        except ClientError:
            pass
    if not ds_id:
        print("[bedrock-kb] create_data_source agent-context-seed")
        ds = br.create_data_source(
            knowledgeBaseId=kb_id,
            name="agent-context-seed",
            dataSourceConfiguration={
                "type": "S3",
                "s3Configuration": {
                    "bucketArn": f"arn:aws:s3:::{bucket}",
                    "inclusionPrefixes": ["seed/"],
                },
            },
        )
        ds_id = ds["dataSource"]["dataSourceId"]

    print(f"[bedrock-kb] start_ingestion_job kb={kb_id} ds={ds_id}")
    try:
        job = br.start_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=ds_id)
        job_id = job["ingestionJob"]["ingestionJobId"]
        for _ in range(60):
            j = br.get_ingestion_job(
                knowledgeBaseId=kb_id, dataSourceId=ds_id, ingestionJobId=job_id
            )["ingestionJob"]
            status = j.get("status")
            print(f"  ingest={status}")
            if status in ("COMPLETE", "FAILED"):
                if status == "FAILED":
                    print(json.dumps(j, default=str)[:800], file=sys.stderr)
                    return 1
                break
            time.sleep(5)
    except ClientError as e:
        print(f"[bedrock-kb] ingestion note: {e}")

    _upsert_gen(
        AWS_BEDROCK_KB_ID=kb_id,
        AWS_BEDROCK_KB_NAME=kb_name,
        AWS_BEDROCK_DS_ID=ds_id,
        AWS_BEDROCK_EMBED_MODEL_ARN=emb_model,
    )
    print(f"[bedrock-kb] ok kb_id={kb_id} ds_id={ds_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
