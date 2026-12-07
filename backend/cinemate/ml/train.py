"""Train production artefacts -> data/models/ (content PCA vectors, PureSVD item factors, text embeddings)."""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from ..config import MODEL_DIR, PROCESSED_DIR
from .models import content_vectors, pure_svd, rating_matrix

SVD_K = 64
SVD_MODE = "rating"  # chosen by offline evaluation, see MODEL_REPORT.md


def train_core() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    G = np.load(PROCESSED_DIR / "genome.npy").astype(np.float32)
    t = time.time()
    C, pca = content_vectors(G)
    np.save(MODEL_DIR / "content.npy", C)
    print(f"[train] content PCA {C.shape} explained={pca.explained_variance_ratio_.sum():.3f} ({time.time()-t:.1f}s)")
    r = pd.read_parquet(PROCESSED_DIR / "ratings_train.parquet")
    t = time.time()
    R = rating_matrix(r.userId.to_numpy(), r.item.to_numpy(), r.rating.to_numpy(), G.shape[0], SVD_MODE)
    Q = pure_svd(R, SVD_K)
    np.save(MODEL_DIR / "item_factors.npy", Q)
    print(f"[train] PureSVD k={SVD_K} on {R.shape} nnz={R.nnz} ({time.time()-t:.1f}s)")
    (MODEL_DIR / "meta.json").write_text(json.dumps({"svd_k": SVD_K, "svd_mode": SVD_MODE, "content_dim": int(C.shape[1]),
                                                     "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S")}))


if __name__ == "__main__":
    train_core()
