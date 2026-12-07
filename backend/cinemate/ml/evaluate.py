"""Offline evaluation of film recommenders (strong-generalisation protocol).

* Validation and test users are disjoint and entirely removed from training (no user leakage).
* For each held-out user, ratings are sorted by time: the earliest 80% are the fold-in profile,
  the latest 20% are the target (no temporal leakage within the user).
* Relevant = target items rated >= 4. Profile items are excluded from rankings.
* Hybrid blend weights are tuned on the validation users only, then reported on test users.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from ..config import MODEL_DIR, PROCESSED_DIR, ROOT_DIR
from .models import LIKE_THRESHOLD, content_scores, content_vectors, mmr, pure_svd, rating_matrix, svd_scores, user_vector, zscore

K = 10
rng = np.random.default_rng(42)


def split_users(r: pd.DataFrame, n_val: int, n_test: int):
    counts = r.userId.value_counts()
    eligible = counts[counts >= 20].index.to_numpy()
    chosen = rng.choice(eligible, n_val + n_test, replace=False)
    return set(chosen[:n_val]), set(chosen[n_val:])


def holdout(r: pd.DataFrame, users: set) -> list[tuple]:
    out = []
    for _, g in r[r.userId.isin(users)].sort_values("timestamp").groupby("userId"):
        cut = int(len(g) * 0.8)
        prof, tgt = g.iloc[:cut], g.iloc[cut:]
        rel = set(tgt.item[tgt.rating >= LIKE_THRESHOLD])
        if rel:
            out.append((prof.item.to_numpy(), prof.rating.to_numpy(), rel))
    return out


def metrics(recs: list[list[int]], cases, C: np.ndarray, pop_prob: np.ndarray, n_items: int) -> dict:
    P = R = N = 0.0
    ild = []
    nov = []
    seen = set()
    disc = 1 / np.log2(np.arange(2, K + 2))
    for rec, (_, _, rel) in zip(recs, cases):
        hits = np.array([i in rel for i in rec], dtype=float)
        P += hits.sum() / K
        R += hits.sum() / len(rel)
        idcg = disc[: min(len(rel), K)].sum()
        N += (hits * disc[: len(hits)]).sum() / idcg
        v = C[rec]
        S = v @ v.T
        ild.append(1 - (S.sum() - K) / (K * (K - 1)))
        nov.append(float(np.mean(-np.log2(pop_prob[rec]))))
        seen.update(rec)
    n = len(recs)
    return {"precision@10": P / n, "recall@10": R / n, "ndcg@10": N / n, "coverage": len(seen) / n_items,
            "diversity_ild": float(np.mean(ild)), "novelty_bits": float(np.mean(nov))}


def topk(scores: np.ndarray, exclude: np.ndarray, k: int = K) -> list[int]:
    s = scores.copy()
    s[exclude] = -np.inf
    idx = np.argpartition(-s, k)[:k]
    return idx[np.argsort(-s[idx])].tolist()


def run(n_val: int = 1500, n_test: int = 4000) -> dict:
    t0 = time.time()
    G = np.load(PROCESSED_DIR / "genome.npy").astype(np.float32)
    movies = pd.read_parquet(PROCESSED_DIR / "movies.parquet", columns=["movie_id", "bayes_rating"])
    r = pd.read_parquet(PROCESSED_DIR / "ratings_train.parquet")
    n_items = G.shape[0]
    val_u, test_u = split_users(r, n_val, n_test)
    train = r[~r.userId.isin(val_u | test_u)]
    val, test = holdout(r, val_u), holdout(r, test_u)
    print(f"[eval] train ratings={len(train)} val users={len(val)} test users={len(test)}")

    pop = np.bincount(train.item, minlength=n_items).astype(np.float32)
    pop_prob = (pop + 1) / (pop.sum() + n_items)
    # quality prior recomputed from TRAIN users only (the catalogue's bayes_rating uses all users -> leak)
    s = np.bincount(train.item, weights=train.rating, minlength=n_items)
    C0, m = train.rating.mean(), 50
    bayes = ((s + m * C0) / (pop + m)).astype(np.float32)
    C, _ = content_vectors(G)

    factors = {}
    for mode in ("binary", "rating", "centered"):
        for k in (32, 64, 128, 256) if mode == "rating" else (64,):
            t = time.time()
            Rm = rating_matrix(train.userId.to_numpy(), train.item.to_numpy(), train.rating.to_numpy(), n_items, mode)
            factors[(mode, k)] = pure_svd(Rm, k)
            print(f"[eval] PureSVD {mode} k={k} {time.time()-t:.0f}s")

    def model_fns():
        yield "Popularity (baseline)", lambda it, ra: np.log1p(pop)
        yield "Top-rated Bayesian (baseline)", lambda it, ra: bayes
        yield "Content: tag-genome profile", lambda it, ra: content_scores(C, it, ra)
        for (mode, k), Q in factors.items():
            yield f"PureSVD {mode} k={k}", (lambda Q, mode: lambda it, ra: svd_scores(Q, it, user_vector(it, ra, mode)))(Q, mode)

    results = {}
    for name, fn in model_fns():
        recs = [topk(fn(it, ra), it) for it, ra, _ in test]
        results[name] = metrics(recs, test, C, pop_prob, n_items)
        print(f"[eval] {name}: " + ", ".join(f"{k}={v:.4f}" for k, v in results[name].items()))

    # --- hybrid: z(SVD) + a*z(content) + b*z(log pop); tune (a, b) on validation users only,
    #     separately for warm profiles and cold-start profiles (first 5 ratings)
    Q = factors[("rating", 64)]
    COLD_POP_CAP = 4.0

    def comps(cases):
        return [(zscore(svd_scores(Q, it, user_vector(it, ra))), zscore(content_scores(C, it, ra)), zscore(np.log1p(pop)), it) for it, ra, _ in cases]

    def tune(cases, label, pop_cap=None):
        """Grid search on validation NDCG. `pop_cap` is a product constraint: on 5-rating profiles NDCG keeps
        rising with the popularity weight (MovieLens targets are popularity-biased), which would turn
        cold-start into a generic top chart and drown genre choices and the explorer mode. We take the best
        weights with pop_w <= pop_cap and report the unconstrained optimum next to it (MODEL_REPORT.md)."""
        cs = comps(cases)
        best, best_ndcg, grid = (0, 0), -1.0, []
        for a in (0.0, 0.25, 0.5, 1.0, 1.5, 2.0):
            for b in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.5, 4.0, 6.0, 10.0):
                recs = [topk(s1 + a * s2 + b * s3, it) for s1, s2, s3, it in cs]
                nd = metrics(recs, cases, C, pop_prob, n_items)["ndcg@10"]
                grid.append({"profile": label, "content_w": a, "pop_w": b, "val_ndcg@10": round(nd, 4)})
                if nd > best_ndcg and (pop_cap is None or b <= pop_cap):
                    best, best_ndcg = (a, b), nd
        print(f"[eval] {label} hybrid best on validation: content_w={best[0]} pop_w={best[1]} ndcg={best_ndcg:.4f}")
        return best, grid

    (a, b), grid = tune(val, "warm")
    val_cold = [(it[:5], ra[:5], rel) for it, ra, rel in val if len(it) >= 5]
    (ca, cb), grid_cold = tune(val_cold, "cold", pop_cap=COLD_POP_CAP)
    grid += grid_cold
    hyb = lambda it, ra: zscore(svd_scores(Q, it, user_vector(it, ra))) + a * zscore(content_scores(C, it, ra)) + b * zscore(np.log1p(pop))
    hyb_cold = lambda it, ra: zscore(svd_scores(Q, it, user_vector(it, ra))) + ca * zscore(content_scores(C, it, ra)) + cb * zscore(np.log1p(pop))
    recs = [topk(hyb(it, ra), it) for it, ra, _ in test]
    results[f"Hybrid (SVD64 + {a}*content + {b}*pop)"] = metrics(recs, test, C, pop_prob, n_items)
    recs = []
    for it, ra, _ in test:
        sc = hyb(it, ra)
        cand = np.array(topk(sc, it, 60))
        recs.append(mmr(cand, sc[cand], C, K, lam=0.8))
    results["Hybrid + MMR (lambda=0.8)"] = metrics(recs, test, C, pop_prob, n_items)

    cold = [(it[:5], ra[:5], rel) for it, ra, rel in test if len(it) >= 5]
    for name, fn in (("Cold-start (5 ratings) Popularity", lambda it, ra: np.log1p(pop)),
                     ("Cold-start (5 ratings) PureSVD", lambda it, ra: svd_scores(Q, it, user_vector(it, ra))),
                     ("Cold-start (5 ratings) Hybrid (warm weights)", hyb),
                     (f"Cold-start (5 ratings) Hybrid (cold weights {ca}/{cb})", hyb_cold)):
        recs = [topk(fn(it, ra), it) for it, ra, _ in cold]
        results[name] = metrics(recs, cold, C, pop_prob, n_items)

    for name in list(results)[-6:]:
        print(f"[eval] {name}: " + ", ".join(f"{k}={v:.4f}" for k, v in results[name].items()))
    report = {"protocol": __doc__.strip(), "k": K, "n_val_users": len(val), "n_test_users": len(test),
              "hybrid_grid": grid, "hybrid_weights": {"content_w": a, "pop_w": b, "cold_content_w": ca, "cold_pop_w": cb, "svd_k": 64},
              "results": {k: {m: round(v, 4) for m, v in d.items()} for k, d in results.items()},
              "runtime_s": round(time.time() - t0)}
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (MODEL_DIR / "eval_results.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    run()
