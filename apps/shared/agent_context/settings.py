from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_id: str = "agent-context"
    cloud_target: str = "local"
    data_dir: Path = ROOT / "data"
    seed_dir: Path = ROOT / "data" / "seed"
    index_dir: Path = ROOT / "data" / "index"
    memory_dir: Path = ROOT / "data" / "memory"
    acl_path: Path = ROOT / "data" / "acl" / "acl.yaml"

    chat_ui_port: int = 5776
    sample_api_port: int = 5786
    agent_api_port: int = 5787
    keycloak_port: int = 5788

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_chat_model: str = "openrouter/free"
    openrouter_embed_model: str = "nvidia/nemotron-3.5-embed-1b:free"

    # Azure / Foundry (injected by provision; also readable from env)
    azure_tenant_id: str = ""
    azure_key_vault_url: str = ""
    azure_search_endpoint: str = ""
    azure_search_api_key: str = ""
    azure_search_index: str = "agent-context-chunks"
    azure_foundry_iq_kb: str = "agent-context-kb"
    azure_foundry_iq_ks: str = "agent-context-ks"
    azure_require_cloud_services: bool = True
    foundry_project_endpoint: str = ""
    foundry_memory_store_name: str = "agent-context-memory"
    foundry_memory_api_version: str = "2025-11-15-preview"

    # GCP / Agent Engine (injected by provision; also readable from env)
    gcp_project: str = ""
    gcp_location: str = "us-central1"
    gcp_secrets_prefix: str = ""
    gcp_openrouter_secret_id: str = ""
    gcp_gcs_knowledge_bucket: str = ""
    gcp_firestore_database: str = "(default)"
    gcp_firestore_collection: str = "agent_context_chunks"
    gcp_firestore_embed_dim: int = 384
    # Knowledge: agent-search (default Foundry IQ analogue) | firestore-openrouter (interim)
    gcp_knowledge_backend: str = "agent-search"
    gcp_agent_search_location: str = "global"
    gcp_agent_search_data_store_id: str = ""
    gcp_agent_search_engine_id: str = ""
    gcp_memory_bank_engine_id: str = ""
    gcp_memory_bank_engine_name: str = "agent-context-memory"
    gcp_require_cloud_services: bool = True

    # AWS / AgentCore (injected by provision; also readable from env)
    aws_region: str = "us-east-1"
    aws_secrets_prefix: str = ""
    aws_openrouter_secret_name: str = ""
    aws_s3_knowledge_bucket: str = ""
    aws_agentcore_memory_id: str = ""
    aws_agentcore_memory_name: str = "agent_context_memory"
    aws_bedrock_kb_id: str = ""
    aws_bedrock_kb_name: str = "agent-context-kb"
    aws_bedrock_ds_id: str = ""
    # Interim knowledge: AOSS + OpenRouter (Bedrock KB deferred until embed quota > 0)
    aws_aoss_collection_endpoint: str = ""
    aws_aoss_index_name: str = "agent-context-chunks-384"
    aws_aoss_embed_dim: int = 384  # matches data/presets/embed_presets.json (OpenRouter regen may change)
    aws_knowledge_backend: str = "aoss-openrouter"  # aoss-openrouter | bedrock-kb
    aws_require_cloud_services: bool = True

    keycloak_url: str = "http://localhost:5788"
    keycloak_realm: str = "agent-context"
    keycloak_client_id: str = "agent-api"
    keycloak_client_secret: str = "agent-api-secret"
    obo_audience: str = "sample-apis"

    engineer_user_id: str = "engineer-001"
    engineer_username: str = "engineer"
    manager_user_id: str = "manager-001"
    manager_username: str = "manager"

    pii_redact_ingest: bool = True
    pii_redact_prompt: bool = True
    pii_redact_response: bool = True
    pii_redact_logs: bool = True
    guardrails_enabled: bool = True
    eval_gate: str = "advisory"
    short_term_max_messages: int = 40

    sample_api_url: str = "http://localhost:5786"
    agent_api_url: str = "http://localhost:5787"
    chat_ui_url: str = "http://localhost:5776"

    # Local JWT mode when Keycloak is down (still role/user claims; not god-mode)
    local_auth_hmac_secret: str = "local-dev-hmac-change-me-32b-min!!"
    allow_local_jwt: bool = True

    # LangSmith tracing (cloud — no local Docker)
    langsmith_api_key: str = ""
    langsmith_project: str = "agent-context"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_app_url: str = "https://smith.langchain.com"


def _resolve(path: Path) -> Path:
    if path.is_absolute():
        return path
    return (ROOT / path).resolve()


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir = _resolve(s.data_dir)
    s.seed_dir = _resolve(s.seed_dir)
    s.index_dir = _resolve(s.index_dir)
    s.memory_dir = _resolve(s.memory_dir)
    s.acl_path = _resolve(s.acl_path)
    return s
