#!/usr/bin/env python3
"""Generate data/index/embed_presets.json from seed chunks.

Prefers OpenRouter (OPENROUTER_EMBED_MODEL). Falls back to TF-IDF+SVD seed presets
when OpenRouter free-tier quota is exhausted — never writes all-zero dummy vectors.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "shared"))

from agent_context.index import build_index  # noqa: E402
from agent_context.openrouter_embed import DEFAULT_DIM, OpenRouterEmbedError, embed_texts  # noqa: E402
from agent_context.settings import get_settings  # noqa: E402

OUT = ROOT / "data" / "presets" / "embed_presets.json"
ENC = ROOT / "data" / "presets" / "embed_presets_encoder.joblib"


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _write(presets: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(presets), encoding="utf-8")
    print(f"[presets] wrote {OUT} chunks={len(presets['chunks'])} dim={presets['dimensions']}")


def main() -> int:
    if (ROOT / ".env").is_file():
        for line in (ROOT / ".env").read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export ") :]
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

    settings = get_settings()
    rows = build_index(settings, redact_ingest=True)
    texts = [r["text"] for r in rows]

    # --- OpenRouter ---
    try:
        vecs = embed_texts(settings, texts, retries=3)
        dim = len(vecs[0])
        presets = {
            "model": settings.openrouter_embed_model,
            "provider": "openrouter",
            "dimensions": dim,
            "space": "l2",
            "chunks": {
                r["chunk_id"]: {
                    "embedding": _norm([float(x) for x in v]),
                    "kb_or_policy_id": r["kb_or_policy_id"],
                    "title": r["title"],
                    "text_sha256": hashlib.sha256(r["text"].encode()).hexdigest()[:16],
                }
                for r, v in zip(rows, vecs)
            },
        }
        if ENC.exists():
            ENC.unlink()
        _write(presets)
        return 0
    except OpenRouterEmbedError as e:
        print(f"[presets] OpenRouter unavailable ({e}); building TF-IDF+SVD seed presets…")

    # --- Seed TF-IDF+SVD fallback (real corpus vectors, not zeros) ---
    import joblib

    from agent_context.embed_presets import TfidfSvdPad

    dim = int(os.environ.get("AWS_AOSS_EMBED_DIM") or 384)
    enc = TfidfSvdPad(dim=dim).fit(texts)
    Y = enc.transform(texts)
    joblib.dump(enc, ENC)
    presets = {
        "model": f"tfidf-svd-{enc.n_comp}-pad{dim}",
        "provider": "seed-presets",
        "dimensions": dim,
        "space": "l2",
        "encoder": str(ENC.relative_to(ROOT)),
        "chunks": {
            r["chunk_id"]: {
                "embedding": _norm([float(x) for x in v]),
                "kb_or_policy_id": r["kb_or_policy_id"],
                "title": r["title"],
                "text_sha256": hashlib.sha256(r["text"].encode()).hexdigest()[:16],
            }
            for r, v in zip(rows, Y)
        },
    }
    _write(presets)
    print(f"[presets] encoder → {ENC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
