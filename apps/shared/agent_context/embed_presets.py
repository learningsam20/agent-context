"""Seed embed presets for AOSS — real vectors only (no placeholder/dummy embeddings).

Priority:
1. Live OpenRouter embed (when quota allows)
2. On-disk presets at data/presets/embed_presets.json (+ optional encoder joblib)
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from agent_context.openrouter_embed import OpenRouterEmbedError, embed_texts
from agent_context.settings import ROOT, Settings

PRESETS_PATH = ROOT / "data" / "presets" / "embed_presets.json"
ENCODER_PATH = ROOT / "data" / "presets" / "embed_presets_encoder.joblib"


class TfidfSvdPad:
    """Corpus TF-IDF + TruncatedSVD encoder used for seed presets / query parity."""

    def __init__(self, dim: int = 384):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.dim = dim
        self.tfidf = TfidfVectorizer(max_features=4096, ngram_range=(1, 2), stop_words="english")
        self.svd = None
        self.n_comp = 0

    def fit(self, docs: list[str]):
        from sklearn.decomposition import TruncatedSVD

        X = self.tfidf.fit_transform(docs)
        k = min(64, X.shape[0] - 1, X.shape[1] - 1)
        self.svd = TruncatedSVD(n_components=k, random_state=42)
        self.svd.fit(X)
        self.n_comp = k
        return self

    def transform(self, docs: list[str]):
        Y = self.svd.transform(self.tfidf.transform(docs))
        out = np.zeros((Y.shape[0], self.dim), dtype=np.float64)
        out[:, : Y.shape[1]] = Y
        return out


class EmbedPresetsError(RuntimeError):
    pass


def _l2_normalize(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]


def load_presets(path: Path | None = None) -> dict[str, Any]:
    p = path or PRESETS_PATH
    if not p.is_file():
        raise EmbedPresetsError(f"embed presets missing: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def preset_dim(presets: dict[str, Any] | None = None) -> int:
    data = presets or load_presets()
    return int(data.get("dimensions") or 0)


def vectors_for_chunks(
    settings: Settings,
    rows: Sequence[dict[str, Any]],
    *,
    allow_live: bool = True,
) -> tuple[list[list[float]], str]:
    """Return embeddings aligned with rows. Never returns dummy/zero placeholders."""
    # 1) Live OpenRouter
    if allow_live and (settings.openrouter_api_key or "").strip():
        try:
            vecs = embed_texts(settings, [r["text"] for r in rows], retries=2)
            return [_l2_normalize(v) for v in vecs], f"openrouter:{settings.openrouter_embed_model}"
        except OpenRouterEmbedError:
            pass

    # 2) On-disk presets (must cover every chunk_id; text hash checked when present)
    presets = load_presets()
    chunks = presets.get("chunks") or {}
    out: list[list[float]] = []
    for row in rows:
        cid = row["chunk_id"]
        entry = chunks.get(cid)
        if not entry or not entry.get("embedding"):
            raise EmbedPresetsError(
                f"No preset embedding for chunk_id={cid}. "
                f"Run: python aws/scripts/generate_embed_presets.py"
            )
        expected = entry.get("text_sha256")
        if expected:
            got = hashlib.sha256(row["text"].encode()).hexdigest()[:16]
            if got != expected:
                raise EmbedPresetsError(
                    f"Preset stale for {cid} (seed text changed). Regenerate embed presets."
                )
        vec = [float(x) for x in entry["embedding"]]
        if not any(abs(x) > 0 for x in vec):
            raise EmbedPresetsError(f"Preset for {cid} is an all-zero dummy — regenerate.")
        out.append(vec)
    return out, str(presets.get("provider") or "presets")


def embed_query_preset(settings: Settings, query: str) -> list[float]:
    """Embed a query with the same encoder that produced doc presets when possible."""
    # Prefer live OpenRouter if presets were produced by OpenRouter
    try:
        presets = load_presets()
    except EmbedPresetsError:
        presets = {}

    provider = str(presets.get("provider") or "")
    if provider.startswith("openrouter") or provider == "":
        try:
            return _l2_normalize(embed_texts(settings, [query], retries=2)[0])
        except OpenRouterEmbedError:
            if not provider:
                raise

    if ENCODER_PATH.is_file():
        import joblib

        pipe = joblib.load(ENCODER_PATH)
        vec = pipe.transform([query])
        if hasattr(vec, "toarray"):
            vec = vec.toarray()
        row = [float(x) for x in vec[0].tolist()]
        dim = int(presets.get("dimensions") or len(row))
        if len(row) < dim:
            row = row + [0.0] * (dim - len(row))
        return _l2_normalize(row[:dim])

    raise EmbedPresetsError(
        "Cannot embed query: OpenRouter unavailable and no embed_presets_encoder.joblib. "
        "Regenerate presets or restore OpenRouter free-tier quota."
    )
