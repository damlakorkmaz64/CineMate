"""Offline evaluation of user-to-user compatibility on SYNTHETIC "taste twin" profiles.

There is no public ground truth for "these two people became good film friends", so we use a proxy that
can be built from real MovieLens histories (this is a synthetic benchmark, NOT a measure of real-world
friendship success):

  * Pick N held-out MovieLens users (removed from SVD training -> no leakage through CF factors).
  * Split each user's real ratings into two pseudo-profiles A_i and B_i ("twins": same underlying taste).
  * For every A_i, rank all B_j by compatibility. A good measure ranks the twin B_i near the top.

Scenarios
  overlap  : A and B each get an independent random 70% of the ratings (≈50% shared films) and B's stars
             get N(0, 0.5) noise -> tests rating *agreement* on co-watched films plus taste similarity.
  disjoint : a random 50/50 partition (no common films) -> co-watch measures are blind; only taste
             generalisation (content / CF / genre) can find the twin.

Also reports score inflation: the distribution of scores for non-twin pairs by number of co-rated films
(pairs with 1–2 common films must not get extreme scores).

    python -m cinemate.ml.evaluate_matching [--users 300]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import time

import numpy as np
import pandas as pd

from ..config import MODEL_DIR, PROCESSED_DIR
from .catalog import load_catalog
from .matching import build_profile, compatibility, rating_agreement
from .models import pure_svd, rating_matrix
from .recommender import UserTaste
from .train import SVD_K, SVD_MODE

METHODS = ["full", "agreement", "taste", "cf", "liked_jacc", "genre", "random"]


def _taste(items: np.ndarray, ratings: np.ndarray) -> UserTaste:
    return UserTaste(ratings={int(i): float(r) for i, r in zip(items, ratings)})


def _split(g: pd.DataFrame, scenario: str, rng: np.random.Generator) -> tuple[UserTaste, UserTaste]:
    items, r = g.item.to_numpy(), g.rating.to_numpy().astype(float)
    n = len(items)
    if scenario == "disjoint":
        perm = rng.permutation(n)
        a, b = perm[: n // 2], perm[n // 2:]
        return _taste(items[a], r[a]), _taste(items[b], r[b])
    a = rng.random(n) < 0.7
    b = rng.random(n) < 0.7
    rb = np.clip(np.round((r[b] + rng.normal(0, 0.5, b.sum())) * 2) / 2, 0.5, 5.0)
    return _taste(items[a], r[a]), _taste(items[b], rb)


def _score(method: str, comp: dict, rng: np.random.Generator) -> float:
    if method == "full":
        return comp["exact"] + 1e-6 * rng.random()  # unrounded value; tiny jitter breaks exact ties fairly
    if method == "random":
        return float(rng.random())
    v = comp["components"].get(method)
    return (-1.0 if v is None else float(v)) + 1e-6 * rng.random()


def run(n_users: int = 300, seed: int = 0) -> dict:
    t0 = time.time()
    rng = np.random.default_rng(seed)
    r = pd.read_parquet(PROCESSED_DIR / "ratings_train.parquet")
    counts = r.userId.value_counts()
    pool = counts[(counts >= 60) & (counts <= 600)].index.to_numpy()
    eval_users = rng.choice(pool, n_users, replace=False)
    held = r.userId.isin(eval_users)

    cat = load_catalog()
    tr = r[~held]
    R = rating_matrix(tr.userId.to_numpy(), tr.item.to_numpy(), tr.rating.to_numpy(), cat.n, SVD_MODE)
    cat = dataclasses.replace(cat, item_factors=pure_svd(R, SVD_K))
    print(f"[match-eval] retrained SVD without {n_users} eval users ({time.time()-t0:.0f}s)")

    groups = {u: g for u, g in r[held].groupby("userId")}
    out: dict = {"n_users": n_users, "seed": seed, "synthetic": True, "scenarios": {}}
    for scenario in ("overlap", "disjoint"):
        ts = time.time()
        A, B = [], []
        for u in eval_users:
            a, b = _split(groups[u], scenario, rng)
            A.append(build_profile(cat, a))
            B.append(build_profile(cat, b))
        ranks = {m: [] for m in METHODS}
        twin_scores, other = [], []  # (score, n_common) for non-twins
        for i in range(n_users):
            scores = {m: np.empty(n_users) for m in METHODS}
            for j in range(n_users):
                comp = compatibility(A[i], B[j])
                for m in METHODS:
                    scores[m][j] = _score(m, comp, rng)
                if i == j:
                    twin_scores.append(comp["score"])
                elif j % 3 == 0:
                    other.append((comp["score"], comp["common_rated"]))
            for m in METHODS:
                ranks[m].append(int((scores[m] > scores[m][i]).sum()) + 1)
        res = {}
        for m in METHODS:
            rk = np.array(ranks[m])
            res[m] = {"MRR": round(float((1 / rk).mean()), 4), "Hit@1": round(float((rk <= 1).mean()), 4),
                      "Hit@5": round(float((rk <= 5).mean()), 4), "Hit@10": round(float((rk <= 10).mean()), 4),
                      "median_rank": float(np.median(rk))}
        o = np.array(other)
        infl = {}
        for name, lo, hi in (("0", 0, 0), ("1-2", 1, 2), ("3-9", 3, 9), ("10+", 10, 10**9)):
            sel = o[(o[:, 1] >= lo) & (o[:, 1] <= hi), 0] if len(o) else np.array([])
            if len(sel):
                infl[name] = {"pairs": int(len(sel)), "mean": round(float(sel.mean()), 1), "std": round(float(sel.std()), 1),
                              "share_ge_80": round(float((sel >= 80).mean()), 4), "share_le_20": round(float((sel <= 20).mean()), 4)}
        out["scenarios"][scenario] = {"ranking": res, "twin_score_mean": round(float(np.mean(twin_scores)), 1),
                                      "non_twin_score_mean": round(float(o[:, 0].mean()), 1) if len(o) else None,
                                      "non_twin_by_common": infl, "seconds": round(time.time() - ts, 1)}
        print(f"[match-eval] {scenario}: " + ", ".join(f"{m} MRR={res[m]['MRR']}" for m in METHODS))

    # sanity check of the shrinkage itself on a toy case: 2 identical ratings must not look like 'perfect agreement'
    few, n_few = rating_agreement({1: 5.0, 2: 1.0}, {1: 5.0, 2: 1.0})
    out["agreement_two_common_example"] = {"agreement": round(float(few), 3) if few is not None else None, "n_common": n_few}
    out["seconds"] = round(time.time() - t0, 1)
    (MODEL_DIR / "matching_eval.json").write_text(json.dumps(out, indent=2))
    print(f"[match-eval] wrote {MODEL_DIR / 'matching_eval.json'} ({out['seconds']}s)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=300)
    a = ap.parse_args()
    run(a.users)
