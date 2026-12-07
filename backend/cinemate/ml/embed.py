"""Build multilingual sentence embeddings for films and tag-genome tags (local ONNX model, CPU)."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from ..config import MODEL_DIR, PROCESSED_DIR
from .catalog import Embedder


def movie_text(r) -> str:
    parts = [f"{r.title} ({int(r.year)})" if pd.notna(r.year) else r.title]
    if len(r.genres):
        parts.append("Genres: " + ", ".join(r.genres))
    if len(r.themes):
        parts.append("Themes: " + ", ".join(list(r.themes)[:8]))
    if len(r.keywords):
        parts.append("Keywords: " + ", ".join(list(r.keywords)[:8]))
    if r.overview:
        ov = str(r.overview)
        # Wikipedia intros start with production facts; keep the first ~450 chars that usually carry the premise
        parts.append(ov[:450])
    return ". ".join(parts)


def build(batch_size: int = 64) -> None:
    df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
    tags = pd.read_json(PROCESSED_DIR / "genome_tags.json", typ="series").tolist()
    emb = Embedder()
    t = time.time()
    E = emb.encode([movie_text(r) for r in df.itertuples(index=False)], batch_size=batch_size)
    np.save(MODEL_DIR / "text_emb.npy", E.astype(np.float32))
    T = emb.encode([f"a {x} movie" for x in tags], batch_size=batch_size)
    np.save(MODEL_DIR / "tag_emb.npy", T.astype(np.float32))
    print(f"[embed] films {E.shape}, tags {T.shape} in {time.time() - t:.0f}s with {emb.model_name}")


if __name__ == "__main__":
    build()
