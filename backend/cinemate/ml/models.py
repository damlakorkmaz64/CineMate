"""Offline-trainable recommender components shared by training, evaluation and the online engine.

All models score the *full catalogue* for a user given only that user's own ratings
(fold-in). That means brand-new app users get personalised scores without retraining.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:  # scipy / scikit-learn are only needed offline (training); keep them out of the API's memory
    import scipy.sparse as sp
    from sklearn.decomposition import PCA

LIKE_THRESHOLD = 4.0  # MovieLens 0.5-5 scale; app uses 1-5 stars -> same threshold


def content_vectors(genome: np.ndarray, dim: int = 64, seed: int = 0) -> tuple[np.ndarray, PCA]:
    """PCA-compress the 1128-d tag genome into a dense, L2-normalised taste space."""
    from sklearn.decomposition import PCA
    pca = PCA(n_components=dim, random_state=seed)
    X = pca.fit_transform(genome.astype(np.float32))
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    return X.astype(np.float32), pca


def rating_matrix(users: np.ndarray, items: np.ndarray, ratings: np.ndarray, n_items: int,
                  mode: str = "rating") -> sp.csr_matrix:
    """mode: 'binary' (interaction), 'rating' (raw stars) or 'centered' (stars - user mean)."""
    import scipy.sparse as sp
    uniq, u_idx = np.unique(users, return_inverse=True)
    vals = ratings.astype(np.float32)
    if mode == "binary":
        vals = np.ones_like(vals)
    elif mode == "centered":
        means = np.bincount(u_idx, weights=vals) / np.bincount(u_idx)
        vals = vals - means[u_idx].astype(np.float32)
    return sp.csr_matrix((vals, (u_idx, items)), shape=(len(uniq), n_items), dtype=np.float32)


def pure_svd(R: sp.csr_matrix, k: int = 128, seed: int = 0) -> np.ndarray:
    """PureSVD (Cremonesi et al., 2010). Returns item factors Q (n_items x k); score(u) = (r_u Q) Q^T."""
    from sklearn.utils.extmath import randomized_svd
    _, _, vt = randomized_svd(R, n_components=k, n_iter=5, random_state=seed)
    return vt.T.astype(np.float32)


def user_vector(item_idx: np.ndarray, ratings: np.ndarray, mode: str = "rating") -> np.ndarray:
    r = ratings.astype(np.float32)
    if mode == "binary":
        return np.ones_like(r)
    if mode == "centered":
        return r - r.mean()
    return r


def svd_scores(Q: np.ndarray, item_idx: np.ndarray, weights: np.ndarray) -> np.ndarray:
    if len(item_idx) == 0:
        return np.zeros(Q.shape[0], dtype=np.float32)
    return Q @ (weights @ Q[item_idx])


def content_scores(C: np.ndarray, item_idx: np.ndarray, ratings: np.ndarray) -> np.ndarray:
    """Profile = sum of (rating - personal mean)-weighted content vectors; disliked films push away."""
    if len(item_idx) == 0:
        return np.zeros(C.shape[0], dtype=np.float32)
    w = ratings.astype(np.float32) - (ratings.mean() if len(ratings) > 1 else 3.0)
    if np.allclose(w, 0):
        w = np.ones_like(w)
    prof = w @ C[item_idx]
    n = np.linalg.norm(prof)
    return C @ (prof / n) if n > 0 else np.zeros(C.shape[0], dtype=np.float32)


def zscore(x: np.ndarray) -> np.ndarray:
    s = x.std()
    return (x - x.mean()) / s if s > 0 else x * 0


def mmr(candidates: np.ndarray, relevance: np.ndarray, C: np.ndarray, k: int, lam: float = 0.75) -> list[int]:
    """Maximal Marginal Relevance re-ranking on content vectors to reduce near-duplicate results."""
    cand = list(candidates)
    rel = (relevance - relevance.min()) / (np.ptp(relevance) + 1e-9)
    rel_map = dict(zip(cand, rel))
    chosen: list[int] = []
    sims = np.zeros(len(cand), dtype=np.float32) - 1.0
    vecs = C[cand]
    while cand and len(chosen) < k:
        scores = lam * np.array([rel_map[c] for c in cand]) - (1 - lam) * np.maximum(sims, 0)
        j = int(np.argmax(scores))
        chosen.append(cand[j])
        newsim = vecs @ vecs[j]
        sims = np.maximum(sims, newsim)
        del cand[j]
        vecs = np.delete(vecs, j, axis=0)
        sims = np.delete(sims, j)
    return chosen
