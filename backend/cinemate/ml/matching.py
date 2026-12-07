"""User-to-user taste compatibility for friend discovery.

Signals (each mapped to [0, 1]):
  agreement   - how similarly two people rated the films they BOTH rated (mean-absolute-difference + Pearson),
                significance-weighted by n/(n+8) so 2-3 shared films can't produce a high score
  taste       - cosine of mean-centred tag-genome taste vectors (what they *like*, not just what they watched)
  cf          - cosine of PureSVD user embeddings with the popularity axis removed
  liked_jacc  - Jaccard overlap of liked/favourite films (NOT merely watched films)
  genre       - cosine of liked-genre distributions
  people      - overlap of favourite directors/actors
  discovery   - similarity of mainstream-vs-niche appetite
Final % is shrunk toward 50 by a confidence factor that grows with profile sizes, so sparse profiles
never look like a 95% soulmate.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from .catalog import Catalog
from .recommender import UserTaste

WEIGHTS = {"agreement": 0.22, "taste": 0.26, "cf": 0.16, "liked_jacc": 0.12, "genre": 0.12, "people": 0.06, "discovery": 0.06}


@dataclass
class TasteProfile:
    taste: UserTaste
    liked: set[int]
    taste_vec: np.ndarray | None
    cf_vec: np.ndarray | None
    genre_vec: np.ndarray
    directors: Counter
    cast: Counter
    pop_appetite: float
    top_tags: list[str]
    size: int


def build_profile(cat: Catalog, t: UserTaste) -> TasteProfile:
    items, w = t.weighted_items()
    liked = {i for i in t.liked if i < cat.n}
    taste_vec = cf_vec = None
    genre_vec = np.zeros(len(cat.genre_names), dtype=np.float32)
    top_tags: list[str] = []
    if len(items):
        cw = w - 3.0  # absolute centring keeps "dislikes" negative even for generous raters
        cw[cw == 0] = 0.25
        v = cw @ (cat.content[items] - cat.content_mean)
        n = np.linalg.norm(v)
        taste_vec = v / n if n > 0 else None
        u = w @ cat.item_factors[items]
        u = u[1:]  # first PureSVD factor ~ popularity; drop it so "everyone liked Titanic" isn't taste
        n = np.linalg.norm(u)
        cf_vec = u / n if n > 0 else None
    if liked:
        L = list(liked)
        genre_vec = cat.genre_matrix[L].sum(0)
        genre_vec = genre_vec / (np.linalg.norm(genre_vec) + 1e-9)
        g = cat.genome[L].astype(np.float32).mean(0) - cat.genome_mean
        from .recommender import NOISY_TAG
        top_tags = [cat.tag_names[j] for j in np.argsort(-g)[:30] if not NOISY_TAG.search(cat.tag_names[j])][:8]
    dirs, cast = Counter(), Counter()
    for i in liked:
        dirs.update(cat.directors[i])
        cast.update(cat.cast[i][:5])
    seen = list(t.seen)
    pop = float(cat.pop_pct[seen].mean()) if seen else 0.5
    return TasteProfile(t, liked, taste_vec, cf_vec, genre_vec, dirs, cast, pop, top_tags, len(items))


def _cos01(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    if a is None or b is None:
        return None
    return float((np.dot(a, b) + 1) / 2)


def rating_agreement(ra: dict[int, float], rb: dict[int, float]) -> tuple[float | None, int]:
    common = [i for i in ra if i in rb]
    n = len(common)
    if n < 2:
        return None, n
    x = np.array([ra[i] for i in common], dtype=np.float32)
    y = np.array([rb[i] for i in common], dtype=np.float32)
    mad = 1 - float(np.abs(x - y).mean()) / 4.0
    if n >= 4 and x.std() > 0 and y.std() > 0:
        pear = float(np.corrcoef(x, y)[0, 1])
        return 0.5 * mad + 0.5 * (pear + 1) / 2, n
    return mad, n


def compatibility(a: TasteProfile, b: TasteProfile) -> dict:
    agree, n_common = rating_agreement(a.taste.ratings, b.taste.ratings)
    union = a.liked | b.liked
    comps: dict[str, float | None] = {
        "agreement": agree,
        "taste": _cos01(a.taste_vec, b.taste_vec),
        "cf": _cos01(a.cf_vec, b.cf_vec),
        "liked_jacc": min(1.0, 4 * len(a.liked & b.liked) / len(union)) if union else None,  # x4: Jaccard is tiny in big catalogues
        "genre": float(a.genre_vec @ b.genre_vec) if a.genre_vec.any() and b.genre_vec.any() else None,
        "people": _people(a, b),
        "discovery": 1 - min(1.0, abs(a.pop_appetite - b.pop_appetite) / 0.4),
    }
    weights = dict(WEIGHTS)
    if agree is not None:
        weights["agreement"] *= n_common / (n_common + 8)  # significance weighting (Herlocker et al.)
    # Liked-overlap is only informative when the two have actually seen some of the same films; with
    # little co-watching a 0 would just penalise people with the same taste who watched different films.
    seen_common = len(a.taste.seen & b.taste.seen)
    weights["liked_jacc"] *= seen_common / (seen_common + 8)
    raw_w = {k: weights[k] for k, v in comps.items() if v is not None}
    total = sum(raw_w.values())
    raw = sum(comps[k] * w for k, w in raw_w.items()) / total if total else 0.5
    # stretch: cosine-derived components cluster around 0.5-0.7 -> map [0.45, 0.85] onto [0, 1]
    stretched = float(np.clip((raw - 0.45) / 0.40, 0, 1))
    confidence = min(1.0, np.sqrt(min(a.size, b.size) / 30)) * (0.75 + 0.25 * min(1.0, n_common / 10))
    pct = 50 + (stretched * 100 - 50) * confidence
    # "score" is what users see (whole %, clipped 3-98); "exact" keeps the unrounded value for ranking so
    # many candidates near the cap do not tie
    return {"score": int(round(float(np.clip(pct, 3, 98)))), "exact": round(float(pct), 4), "components": {k: (None if v is None else round(v, 3)) for k, v in comps.items()},
            "confidence": round(float(confidence), 2), "common_rated": n_common}


def _people(a: TasteProfile, b: TasteProfile) -> float | None:
    pa = set(a.directors) | {x for x, c in a.cast.items() if c >= 2}
    pb = set(b.directors) | {x for x, c in b.cast.items() if c >= 2}
    if not pa or not pb:
        return None
    return min(1.0, 3 * len(pa & pb) / len(pa | pb))


def explain(cat: Catalog, a: TasteProfile, b: TasteProfile, comp: dict) -> list[str]:
    out = []
    fav_common = [cat.titles[i] for i in (a.taste.favorites & b.taste.favorites)][:2]
    if fav_common:
        out.append("Ortak favori: " + " & ".join(f"“{t}”" for t in fav_common))
    n = comp["common_rated"]
    ag = comp["components"]["agreement"]
    if n >= 3 and ag is not None:
        out.append(f"Ortak puanladığınız {n} filmde %{int(ag * 100)} aynı fikirdesiniz")
    shared_tags = [t for t in a.top_tags if t in b.top_tags][:3]
    if shared_tags:
        out.append("İkiniz de şunlara bayılıyorsunuz: " + ", ".join(shared_tags))
    dirs = [d for d, _ in (a.directors & b.directors).most_common(2)]
    if dirs:
        out.append("Ortak yönetmen sevgisi: " + ", ".join(dirs))
    if len(out) < 2:
        both = [cat.titles[i] for i in list(a.liked & b.liked)[:2]]
        if both:
            out.append("İkiniz de sevdiniz: " + ", ".join(f"“{t}”" for t in both))
    if len(out) < 2 and comp["components"].get("discovery", 0) and comp["components"]["discovery"] > 0.8:
        out.append("Keşif iştahınız benzer: " + ("az bilinen filmlerin peşindesiniz" if a.pop_appetite < 0.6 else "popüler sinemayı seviyorsunuz"))
    if comp["confidence"] < 0.5:
        out.append("Profiller henüz küçük — puanladıkça uyum daha isabetli olur")
    return out[:3]
