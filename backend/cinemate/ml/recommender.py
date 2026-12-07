"""Online hybrid film recommender.

score = request relevance (semantic embedding + tag-genome projection + reference-film similarity + genre)
      + personal taste (PureSVD fold-in + tag-genome content profile + people affinity - dislike penalty)
      + quality prior + popularity/discovery prior
then hard filters -> MMR diversification -> reasons.
When a request is present it dominates (weight 1.0 vs 0.35 for long-term taste), so "today I want a
comedy" beats "usually watches horror".
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .catalog import Catalog
from .models import mmr, zscore
from .query_parser import MOOD_TAGS, Intent, fold, parse

# "Hidden gems": outside the ~15% most-rated films (every genome film is already fairly well known, so a
# lower cap leaves mostly TV mini-series and films with too few ratings to judge), with enough ratings
# for the quality signal to mean something.
GEM_MAX_POP = 0.85
GEM_MIN_RATINGS = 50
LONG_FORM_MIN = 200  # minutes; mostly TV mini-series in MovieLens, softly demoted unless asked for

GENRE_TR = {"Action": "Aksiyon", "Adventure": "Macera", "Animation": "Animasyon", "Children": "Aile", "Comedy": "Komedi", "Crime": "Suç",
            "Documentary": "Belgesel", "Drama": "Dram", "Fantasy": "Fantastik", "Film-Noir": "Kara Film", "Horror": "Korku", "IMAX": "IMAX",
            "Musical": "Müzikal", "Mystery": "Gizem", "Romance": "Romantik", "Sci-Fi": "Bilim Kurgu", "Thriller": "Gerilim", "War": "Savaş",
            "Western": "Western"}
NOISY_TAG = re.compile(r"^(author:|afi|imdb top|oscar|criterion|tumey|best of|\d{4}$|bad |boring|awful|stupid|predictable|overrated|good$|great$|excellent$|masterpiece$)")


@dataclass
class UserTaste:
    ratings: dict[int, float] = field(default_factory=dict)      # catalogue idx -> 0.5..5
    favorites: set[int] = field(default_factory=set)
    watched: set[int] = field(default_factory=set)
    not_interested: set[int] = field(default_factory=set)
    fav_genres: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    discovery_mode: str = "balanced"

    def weighted_items(self) -> tuple[np.ndarray, np.ndarray]:
        w: dict[int, float] = {}
        for i in self.watched:
            w[i] = 3.5                      # watched, unrated -> mild positive
        for i in self.favorites:
            w[i] = 5.0
        w.update(self.ratings)
        for i in self.favorites:            # favourite beats a lukewarm rating
            w[i] = max(w[i], 4.5)
        if not w:
            return np.zeros(0, dtype=int), np.zeros(0, dtype=np.float32)
        items = np.fromiter(w.keys(), dtype=int)
        return items, np.fromiter(w.values(), dtype=np.float32)

    @property
    def liked(self) -> set[int]:
        return {i for i, r in self.ratings.items() if r >= 4} | set(self.favorites)

    @property
    def disliked(self) -> set[int]:
        return {i for i, r in self.ratings.items() if r <= 2} | set(self.not_interested)

    @property
    def seen(self) -> set[int]:
        return set(self.ratings) | self.watched


@dataclass
class Personal:
    score: np.ndarray
    svd: np.ndarray
    content: np.ndarray
    people: np.ndarray
    confidence: float
    liked_directors: Counter
    liked_cast: Counter


def personal_scores(cat: Catalog, t: UserTaste) -> Personal:
    n = cat.n
    items, w = t.weighted_items()
    # 0 at <=5 interactions (cold-start weights) -> 1 at >=30 (warm weights); both tuned offline
    conf = float(np.clip((len(items) - 5) / 25, 0, 1))
    svd = np.zeros(n, dtype=np.float32)
    content = np.zeros(n, dtype=np.float32)
    if len(items):
        Q = cat.item_factors
        svd = zscore(Q @ (w @ Q[items]))
        cw = w - (w.mean() if len(w) > 2 else 3.0)
        cw[cw == 0] = 0.1
        prof = cw @ cat.content[items]
        nrm = np.linalg.norm(prof)
        if nrm > 0:
            content = zscore(cat.content @ (prof / nrm))
    # people affinity from liked films
    dirs, cast = Counter(), Counter()
    for i in t.liked:
        dirs.update(cat.directors[i])
        cast.update(cat.cast[i][:5])
    people = np.zeros(n, dtype=np.float32)
    if dirs or cast:
        for d, c in dirs.items():
            people[cat.director_items.get(d, [])] += 0.5 * min(c, 3)
        for a, c in cast.items():
            people[cat.cast_items.get(a, [])] += 0.15 * min(c, 3)
        people = np.minimum(people, 2.0)
    # explicit genre preferences from onboarding/profile
    genre = np.zeros(n, dtype=np.float32)
    cols = [cat.genre_index[g] for g in t.fav_genres if g in cat.genre_index]
    if cols:
        genre = cat.genre_matrix[:, cols].sum(1) / len(cols)
    # dislike penalty: similarity to films the user rejected
    penalty = np.zeros(n, dtype=np.float32)
    dis = [i for i in t.disliked if i < n]
    if dis:
        penalty = np.clip(cat.content @ cat.content[dis].T, 0, None).max(1)
        penalty = np.where(penalty > 0.75, (penalty - 0.75) * 4, 0)
    lang = np.zeros(n, dtype=np.float32)
    if t.languages:
        lang = np.isin(cat.languages, t.languages).astype(np.float32)
    hw = cat.hybrid_weights
    cw = conf * hw.get("content_w", 0.25) + (1 - conf) * hw.get("cold_content_w", 0.25)
    pw = conf * hw.get("pop_w", 0.5) + (1 - conf) * hw.get("cold_pop_w", 1.0)
    learned = svd + cw * content + pw * zscore(cat.log_pop)
    if not len(items):  # brand-new user: genre picks + popularity until the first ratings arrive
        learned = pw * zscore(cat.log_pop)
    score = learned + (0.9 - 0.5 * conf) * genre + 0.3 * people + 0.2 * lang - 1.2 * penalty
    return Personal(score.astype(np.float32), svd, content, people, conf, dirs, cast)


def discovery_prior(cat: Catalog, mode: str, intent: Intent | None) -> np.ndarray:
    zp = zscore(cat.log_pop)
    if intent is not None and intent.obscure:
        return -0.5 * zp
    if intent is not None and intent.popular:
        return 0.5 * zp
    # personal score already contains the learned popularity weight; this only shifts it per user preference
    return {"mainstream": 0.25, "balanced": 0.0, "explorer": -0.35}.get(mode, 0.0) * zp


def resolve_titles(cat: Catalog, phrases: list[str]) -> list[int]:
    if not hasattr(cat, "_folded_titles"):
        cat._folded_titles = [fold(t) for t in cat.titles]  # type: ignore[attr-defined]
    ft: list[str] = cat._folded_titles  # type: ignore[attr-defined]
    out = []
    for p in phrases:
        q = fold(p).strip()
        q2 = re.sub(r"^(the|a|an)\s+", "", q)
        cands = [i for i, t in enumerate(ft) if t == q or t == q2 or re.sub(r"^(the|a|an)\s+", "", t) == q2]
        if not cands and len(q) >= 4:
            cands = [i for i, t in enumerate(ft) if t.startswith(q) or (len(q) >= 6 and q in t)]
        if cands:
            best = max(cands, key=lambda i: cat.num_ratings[i])
            if best not in out:
                out.append(best)
    return out


@dataclass
class Filters:
    genres: list[str] = field(default_factory=list)
    exclude_genres: list[str] = field(default_factory=list)
    year_min: int | None = None
    year_max: int | None = None
    runtime_min: int | None = None
    runtime_max: int | None = None
    languages: list[str] = field(default_factory=list)
    min_rating: float | None = None
    include_watched: bool = False
    hidden_gems: bool = False


def merge_filters(intent: Intent | None, f: Filters) -> Filters:
    if intent is None:
        return f
    return Filters(
        genres=f.genres or [g for g in intent.genres],
        exclude_genres=list(dict.fromkeys(f.exclude_genres + intent.exclude_genres)),
        year_min=f.year_min or intent.year_min, year_max=f.year_max or intent.year_max,
        runtime_min=f.runtime_min or intent.runtime_min, runtime_max=f.runtime_max or intent.runtime_max,
        languages=f.languages or ([intent.language] if intent.language else []),
        min_rating=f.min_rating, include_watched=f.include_watched, hidden_gems=f.hidden_gems or intent.obscure,
    )


def hard_mask(cat: Catalog, f: Filters, t: UserTaste, extra_exclude: set[int] = frozenset()) -> np.ndarray:
    m = np.ones(cat.n, dtype=bool)
    gi = cat.genre_index
    if f.genres:
        cols = [gi[g] for g in f.genres if g in gi]
        if cols:  # every requested genre must be present ("romantic comedy" = Romance AND Comedy)
            m &= cat.genre_matrix[:, cols].min(1) > 0
    if f.exclude_genres:
        cols = [gi[g] for g in f.exclude_genres if g in gi]
        if cols:
            m &= cat.genre_matrix[:, cols].max(1) == 0
    if f.year_min:
        m &= cat.years >= f.year_min
    if f.year_max:
        m &= (cat.years <= f.year_max) & (cat.years > 0)
    if f.runtime_max:
        m &= (cat.runtimes > 0) & (cat.runtimes <= f.runtime_max)
    if f.runtime_min:
        m &= cat.runtimes >= f.runtime_min
    if f.languages:
        m &= np.isin(cat.languages, f.languages)
    if f.min_rating:
        m &= cat.bayes >= f.min_rating
    if f.hidden_gems:
        m &= (cat.pop_pct <= GEM_MAX_POP) & (cat.num_ratings >= GEM_MIN_RATINGS)
    excl = set(t.not_interested) | set(extra_exclude)
    if not f.include_watched:
        excl |= t.seen
    if excl:
        m[list(i for i in excl if i < cat.n)] = False
    return m


@dataclass
class QueryRelevance:
    score: np.ndarray
    tags: list[tuple[str, float]]
    refs: list[int]
    avoid: list[str]


def query_relevance(cat: Catalog, intent: Intent) -> QueryRelevance | None:
    n = cat.n
    parts: list[np.ndarray] = []
    # Explicit themes from the TR/EN dictionary: each requested *concept* gets weight 2.0, split across its
    # synonym tags, so "dark + strong female lead" is not dominated by whichever concept has more synonyms.
    # Zero-shot projected tags (similarity 0.42-0.6) only refine them.
    tags: dict[str, float] = {}
    for group in intent.theme_groups or [[t] for t in intent.themes]:
        g = [t for t in group if t in cat.tag_index]
        for t in g:
            tags[t] = tags.get(t, 0.0) + 2.0 / len(g)
    sem = None
    text = intent.text.strip()
    if text and cat.embedder is not None and cat.text_emb is not None:
        q = cat.embedder.encode([text])[0]
        sem = cat.text_emb @ q
        parts.append(0.45 * zscore(sem))
        if cat.tag_emb is not None:  # zero-shot projection of the request onto the tag genome
            sims = cat.tag_emb @ q
            for j in np.argsort(-sims)[:12]:
                name = cat.tag_names[j]
                if sims[j] >= 0.42 and not NOISY_TAG.search(name) and name not in tags and len(tags) < 10:
                    tags[name] = 0.5 * float(sims[j])  # refinements: below any explicitly requested tag
    # Explicit concepts: a concept's score is its best synonym tag (max); concepts are combined as a soft AND
    # (mean + min), so "dark AND strong female lead" needs both rather than excelling at the common one.
    concepts = []
    mood_tags = set(MOOD_TAGS.get(intent.mood, [])) if intent.mood else set()
    for group in intent.theme_groups or [[t] for t in intent.themes]:
        g = [t for t in group if t in cat.tag_index]
        if g:
            G = cat.genome_cols(g)[0]
            # synonyms ("dark", "bleak") are alternatives -> max; a mood's tags describe it together -> mean
            concepts.append(G.mean(1) if set(g) <= mood_tags else G.max(1))
    explicit = set(t for grp in (intent.theme_groups or [[t] for t in intent.themes]) for t in grp)
    if concepts:
        C = np.stack(concepts, 1).astype(np.float32)
        parts.append(0.7 * zscore(0.5 * C.mean(1) + 0.5 * C.min(1)))
    projected = {t: w for t, w in tags.items() if t not in explicit}
    if projected:
        G, names = cat.genome_cols(list(projected))
        w = np.array([projected[t] for t in names], dtype=np.float32)
        parts.append((0.35 if concepts else 0.7) * zscore(G @ (w / w.sum())))
    refs = resolve_titles(cat, intent.reference_phrases)
    if refs:
        csim = (cat.content @ cat.content[refs].T).mean(1)
        Q = cat.item_factors
        qn = Q / (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-9)
        fsim = (qn @ qn[refs].T).mean(1)
        parts.append(0.8 * zscore(csim) + 0.35 * zscore(fsim))
    if intent.genres:
        cols = [cat.genre_index[g] for g in intent.genres if g in cat.genre_index]
        if cols:
            parts.append(0.3 * cat.genre_matrix[:, cols].mean(1))
    avoid = [t for t in intent.avoid_themes if t in cat.tag_index]
    if avoid:
        G, _ = cat.genome_cols(avoid)
        parts.append(-1.0 * np.clip(G.max(1) - 0.5, 0, None) * 2)
    if not parts:
        return None
    score = np.sum(parts, axis=0).astype(np.float32)
    return QueryRelevance(score, sorted(tags.items(), key=lambda x: -x[1]), refs, avoid)


def recommend(cat: Catalog, t: UserTaste, query: str | None = None, filters: Filters | None = None,
              k: int = 20, offset: int = 0, diversify: bool = True) -> dict:
    intent = parse(query) if query and query.strip() else None
    f = merge_filters(intent, filters or Filters())
    mask = hard_mask(cat, f, t)
    pers = personal_scores(cat, t)
    qr = query_relevance(cat, intent) if intent else None
    quality = zscore(cat.bayes)
    prior = discovery_prior(cat, t.discovery_mode, intent)
    if qr is not None:
        score = 1.0 * zscore(qr.score) + 0.35 * zscore(pers.score) + 0.2 * quality + prior
    else:
        score = zscore(pers.score) + 0.15 * quality + prior
    if f.hidden_gems:  # "lesser-known but loved": lean on quality more
        score = score + 0.3 * quality
    if not f.runtime_min:
        score = score - 1.5 * (cat.runtimes > LONG_FORM_MIN)
    score = score - 0.5 * (cat.years <= 0)  # no release year: usually a TV/doc entry with little metadata
    score = np.where(mask, score, -np.inf)
    n_ok = int(mask.sum())
    if n_ok == 0:
        return {"intent": intent_dict(intent, f, qr, cat), "items": [], "total_candidates": 0}
    pool = min(n_ok, max(150, (offset + k) * 4))
    cand = np.argpartition(-score, pool - 1)[:pool]
    cand = cand[np.argsort(-score[cand])]
    if diversify:
        order = mmr(cand, score[cand], cat.content, min(len(cand), offset + k), lam=0.8)
        if qr is None and not f.hidden_gems:
            order = _inject_serendipity(cat, order, cand, score, offset + k)
    else:
        order = cand[: offset + k].tolist()
    page = order[offset: offset + k]
    items = [{**cat.movie_brief(i), "match": _match_pct(score[i], score[cand]), "reasons": reasons(cat, i, t, pers, qr, intent, f)} for i in page]
    return {"intent": intent_dict(intent, f, qr, cat), "items": items, "total_candidates": n_ok}


def _inject_serendipity(cat: Catalog, order: list[int], cand: np.ndarray, score: np.ndarray, k: int) -> list[int]:
    """Guarantee ~15% lesser-known films in personal feeds (exploration / long-tail coverage)."""
    want = max(1, int(round(k * 0.15)))
    have = sum(cat.pop_pct[i] < 0.5 for i in order)
    if have >= want:
        return order
    extra = [int(i) for i in cand if cat.pop_pct[i] < 0.5 and int(i) not in order][: want - have]
    if not extra:
        return order
    keep = order[: len(order) - len(extra)]
    for j, e in enumerate(extra):  # spread through the list rather than appending at the end
        keep.insert(min(len(keep), 3 + j * 5), e)
    return keep


def _match_pct(s: float, pool: np.ndarray) -> int:
    finite = pool[np.isfinite(pool)]
    return int(round(100 * (finite < s).mean())) if len(finite) else 50


def intent_dict(intent: Intent | None, f: Filters, qr: QueryRelevance | None, cat: Catalog) -> dict | None:
    if intent is None and not any([f.genres, f.year_min, f.year_max, f.runtime_max, f.languages]):
        return None
    return {
        "genres": f.genres, "exclude_genres": f.exclude_genres, "year_min": f.year_min, "year_max": f.year_max,
        "runtime_max": f.runtime_max, "runtime_min": f.runtime_min, "languages": f.languages,
        "themes": [t for t, _ in qr.tags[:6]] if qr else [], "avoid_themes": qr.avoid if qr else [],
        "references": [cat.titles[i] for i in qr.refs] if qr else [],
        "mood": intent.mood if intent else None, "hidden_gems": f.hidden_gems,
        "popular": bool(intent and intent.popular),
    }


def reasons(cat: Catalog, i: int, t: UserTaste, pers: Personal, qr: QueryRelevance | None,
            intent: Intent | None, f: Filters) -> list[dict]:
    out: list[dict] = []
    if qr is not None:
        for r in qr.refs:
            sim = float(cat.content[i] @ cat.content[r])
            if sim > 0.5:
                out.append({"type": "reference", "text": f"“{cat.titles[r]}” ile tematik olarak %{int(sim * 100)} benzer"})
                break
        hit = [name for name, _ in qr.tags if float(cat.genome[i, cat.tag_index[name]]) >= 0.6][:3]
        if hit:
            out.append({"type": "themes", "text": "İstediğin temalar: " + ", ".join(hit), "tags": hit})
    if f.runtime_max and cat.runtimes[i]:
        out.append({"type": "filter", "text": f"{cat.runtimes[i]} dk — istediğin süreye uygun"})
    liked = [j for j in t.liked if j < cat.n]
    if liked and len(out) < 3:
        sims = cat.content[liked] @ cat.content[i]
        j = int(np.argmax(sims))
        if sims[j] > 0.6:
            out.append({"type": "taste", "text": f"Sevdiğin “{cat.titles[liked[j]]}” filmine benziyor", "movie_id": int(cat.movie_ids[liked[j]])})
    if len(out) < 3:
        d = [x for x in cat.directors[i] if pers.liked_directors[x]]
        a = [x for x in cat.cast[i][:5] if pers.liked_cast[x] >= 2]
        if d:
            out.append({"type": "people", "text": f"Sevdiğin yönetmen: {d[0]}"})
        elif a:
            out.append({"type": "people", "text": f"Sık beğendiğin oyuncu: {a[0]}"})
    if len(out) < 3 and pers.confidence > 0.3 and pers.svd[i] > 1.5:
        out.append({"type": "community", "text": "Senin gibi izleyiciler bu filmi çok sevdi"})
    if len(out) < 3 and cat.pop_pct[i] < 0.35:
        out.append({"type": "discovery", "text": "Az bilinen bir keşif — az izlenmiş ama çok sevilmiş"})
    if len(out) < 3 and cat.bayes[i] >= 3.9:
        out.append({"type": "quality", "text": f"İzleyici puanı {cat.bayes[i]:.1f}/5 ({int(cat.num_ratings[i]):,} oy)".replace(",", ".")})
    if not out and t.fav_genres:
        g = [x for x in cat.movies.genres.iat[i] if x in t.fav_genres]
        if g:
            out.append({"type": "genre", "text": f"Favori türün: {GENRE_TR.get(g[0], g[0])}"})
    if not out:
        out.append({"type": "quality", "text": f"İzleyici puanı {cat.bayes[i]:.1f}/5"})
    return out[:3]


def similar_movies(cat: Catalog, idx: int, k: int = 12, t: UserTaste | None = None) -> list[dict]:
    csim = cat.content @ cat.content[idx]
    Q = cat.item_factors
    qn = Q[idx] / (np.linalg.norm(Q[idx]) + 1e-9)
    fsim = (Q @ qn) / (np.linalg.norm(Q, axis=1) + 1e-9)
    score = zscore(csim) + 0.5 * zscore(fsim) + 0.15 * zscore(cat.bayes)
    score[idx] = -np.inf
    if t is not None:
        score[list(t.not_interested)] = -np.inf
    cand = np.argpartition(-score, 80)[:80]
    order = mmr(cand, score[cand], cat.content, k, lam=0.85)
    return [{**cat.movie_brief(i), "similarity": int(round(100 * max(0.0, float(csim[i]))))} for i in order]


def joint_recommend(cat: Catalog, a: UserTaste, b: UserTaste, names: tuple[str, str], k: int = 12, query: str | None = None) -> dict:
    """Group recommendation for two friends: least-misery + average aggregation on per-user percentiles,
    so neither person's taste dominates. Excludes anything either of them has already seen."""
    pa, pb = personal_scores(cat, a), personal_scores(cat, b)
    intent = parse(query) if query else None
    f = merge_filters(intent, Filters())
    mask = hard_mask(cat, f, a, extra_exclude=b.seen | b.not_interested)
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return {"items": []}

    def pct(x: np.ndarray) -> np.ndarray:
        r = np.empty(len(x), dtype=np.float32)
        r[np.argsort(x)] = np.linspace(0, 1, len(x))
        return r

    qa, qb = pct(pa.score[idx]), pct(pb.score[idx])
    joint = 0.6 * np.minimum(qa, qb) + 0.4 * (qa + qb) / 2 + 0.08 * zscore(cat.bayes[idx]) / 3
    if intent:
        qr = query_relevance(cat, intent)
        if qr is not None:
            joint = joint + 0.5 * pct(qr.score[idx])
    top = idx[np.argsort(-joint)[:80]]
    jfull = np.full(cat.n, -np.inf, dtype=np.float32)
    jfull[idx] = joint
    order = mmr(top, jfull[top], cat.content, k, lam=0.8)
    pos = {int(i): j for j, i in enumerate(idx)}
    items = []
    for i in order:
        j = pos[int(i)]
        items.append({**cat.movie_brief(i), "fit": {names[0]: int(qa[j] * 100), names[1]: int(qb[j] * 100)},
                      "reasons": _joint_reasons(cat, i, a, b, names)})
    return {"items": items}


def _joint_reasons(cat: Catalog, i: int, a: UserTaste, b: UserTaste, names: tuple[str, str]) -> list[dict]:
    out = []
    for who, t in zip(names, (a, b)):
        you = who == "Sen"  # second-person grammar for the viewer
        liked = [j for j in t.liked if j < cat.n]
        text = None
        if liked:
            sims = cat.content[liked] @ cat.content[i]
            j = int(np.argmax(sims))
            if sims[j] > 0.55:
                text = f"{who}: {'sevdiğin' if you else 'sevdiği'} “{cat.titles[liked[j]]}” filmine benziyor"
        if text is None:
            g = [x for x in cat.movies.genres.iat[i] if x in t.fav_genres]
            fav = "favori türün" if you else "favori türü"
            text = f"{who}: {fav} {GENRE_TR.get(g[0], g[0])}" if g else f"{who}: zevk {'profiline' if you else 'profiline'} uygun"
        out.append({"type": "joint", "text": text})
    return out
