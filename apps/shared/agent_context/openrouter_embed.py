"""OpenRouter embeddings helper (free-tier models such as Nemotron Embed)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Sequence

from agent_context.settings import Settings

# nvidia/nemotron-3.5-embed-1b (and nemotron-3-embed-1b) native size
DEFAULT_DIM = 2048


class OpenRouterEmbedError(RuntimeError):
    pass


def embed_texts(
    settings: Settings,
    texts: Sequence[str],
    *,
    api_key: str | None = None,
    retries: int = 4,
) -> list[list[float]]:
    """Embed one or more texts via OpenRouter `/embeddings`. Returns vectors in input order."""
    key = (api_key or settings.openrouter_api_key or os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not key:
        raise OpenRouterEmbedError("OPENROUTER_API_KEY required for embeddings")
    base = (settings.openrouter_base_url or "https://openrouter.ai/api/v1").rstrip("/")
    model = settings.openrouter_embed_model or "nvidia/nemotron-3.5-embed-1b:free"
    cleaned = [t if (t or "").strip() else " " for t in texts]
    body = json.dumps({"model": model, "input": cleaned if len(cleaned) > 1 else cleaned[0]}).encode()
    url = f"{base}/embeddings"
    last_err = ""
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/agent-context",
                "X-Title": "agent-context",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            rows = sorted(data.get("data") or [], key=lambda r: int(r.get("index") or 0))
            out = [list(r.get("embedding") or []) for r in rows]
            if len(out) != len(cleaned) or any(not v for v in out):
                raise OpenRouterEmbedError(f"unexpected embedding response size={len(out)}")
            return out
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:400]}"
            if e.code in (429, 502, 503) and attempt + 1 < retries:
                time.sleep(2 ** attempt)
                continue
            raise OpenRouterEmbedError(last_err) from e
        except Exception as e:
            last_err = str(e)
            if attempt + 1 < retries:
                time.sleep(2 ** attempt)
                continue
            raise OpenRouterEmbedError(last_err) from e
    raise OpenRouterEmbedError(last_err or "embed failed")


def embed_query(settings: Settings, query: str, *, api_key: str | None = None) -> list[float]:
    return embed_texts(settings, [query], api_key=api_key)[0]
