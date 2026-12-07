"""Step 4: clean, join and feature-engineer the catalogue -> data/processed/.

Outputs
  movies.parquet          one row per catalogue movie (MovieLens genome movies, deduplicated on IMDb id)
  genome.npy              float16 [n_movies, 1128] tag-genome relevance (aligned with movies.parquet)
  genome_tags.json        tag names
  ratings_train.parquet   compact ratings used for model training (movie index space)
  data_quality.json       missing-value / dedup report
"""
from __future__ import annotations

import json
import re
from collections import Counter

import numpy as np
import pandas as pd

from ..config import PROCESSED_DIR, RAW_DIR
from .wikipedia import title_from_url

ML = RAW_DIR / "ml-25m"
YEAR_RE = re.compile(r"\((\d{4})(?:[-–]\d{0,4})?\)\s*$")
ARTICLE_RE = re.compile(r"^(.*), (The|A|An|Les|Le|La|L'|Il|Der|Die|Das|El|Los|Las)$")
AKA_RE = re.compile(r"\s*\((?:a\.k\.a\. )?[^()]*\)\s*$")


def clean_title(raw: str) -> tuple[str, int | None]:
    raw = raw.strip()
    year = None
    m = YEAR_RE.search(raw)
    if m:
        year = int(m.group(1))
        raw = raw[: m.start()].strip()
    raw = AKA_RE.sub("", raw).strip() or raw  # drop "(Original Title)" / "(a.k.a. X)" suffixes
    m = ARTICLE_RE.match(raw)
    if m:
        art = m.group(2)
        raw = f"{art}{'' if art.endswith(chr(39)) else ' '}{m.group(1)}"
    return raw, year


def _jsonl(path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for x in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(x))
        except json.JSONDecodeError:  # tolerate a partially written last line of a resumable cache
            continue
    return out


def build() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    report: dict = {}

    movies = pd.read_csv(ML / "movies.csv")
    links = pd.read_csv(ML / "links.csv", dtype={"imdbId": str, "tmdbId": "Int64"})
    genome = pd.read_csv(ML / "genome-scores.csv", dtype={"movieId": "int32", "tagId": "int16", "relevance": "float32"})
    gtags = pd.read_csv(ML / "genome-tags.csv")
    ratings = pd.read_csv(ML / "ratings.csv", dtype={"userId": "int32", "movieId": "int32", "rating": "float32", "timestamp": "int64"})
    tags = pd.read_csv(ML / "tags.csv", usecols=["movieId", "tag"])

    report["raw"] = {"movies": len(movies), "ratings": len(ratings), "users": int(ratings.userId.nunique()),
                     "genome_movies": int(genome.movieId.nunique()), "genome_tags": len(gtags)}

    # --- catalogue = movies with a tag genome (needed for thematic search); dedupe on IMDb id
    df = movies[movies.movieId.isin(genome.movieId.unique())].merge(links, on="movieId", how="left")
    before = len(df)
    df = df.dropna(subset=["imdbId"])
    df["imdb_id"] = df.imdbId.map(lambda x: f"tt{int(x):07d}")
    stats = ratings.groupby("movieId").rating.agg(["count", "mean"])
    df = df.join(stats, on="movieId")
    df = df.sort_values("count", ascending=False).drop_duplicates("imdb_id").sort_values("movieId")
    report["dedup"] = {"catalogue_before": before, "dropped_missing_or_duplicate_imdb": before - len(df)}

    parsed = df.title.map(clean_title)
    df["clean_title"] = parsed.map(lambda t: t[0])
    df["year"] = parsed.map(lambda t: t[1]).astype("Int64")
    df["genre_list"] = df.genres.map(lambda g: [] if g == "(no genres listed)" else g.split("|"))
    df = df.rename(columns={"count": "num_ratings", "mean": "avg_rating"})

    # Bayesian average (IMDb-style) so low-count movies don't top quality rankings
    C, m = float(ratings.rating.mean()), 50.0
    df["bayes_rating"] = (df.num_ratings * df.avg_rating + m * C) / (df.num_ratings + m)
    df["popularity_pct"] = df.num_ratings.rank(pct=True)

    # --- Wikidata / Wikipedia enrichment
    wd = {r["imdb"]: r for r in _jsonl(RAW_DIR / "wikidata.jsonl")}
    wp = {r["title"]: r for r in _jsonl(RAW_DIR / "wikipedia.jsonl")}

    def enrich(row):
        r = wd.get(row.imdb_id) or {}
        art = r.get("article")
        page = wp.get(title_from_url(art)) if art else None
        poster = (page or {}).get("poster")
        if poster:
            poster = poster.split("?")[0]
        return pd.Series({
            "original_title": r.get("original_title"),
            "runtime": r.get("runtime"),
            "language": r.get("language"),
            "countries": r.get("countries") or [],
            "directors": r.get("directors") or [],
            "cast": r.get("cast") or [],
            "wikidata_id": r.get("wikidata"),
            "wiki_url": art,
            "overview": (page or {}).get("extract"),
            "poster_url": poster,
        })

    df = pd.concat([df.reset_index(drop=True), df.reset_index(drop=True).apply(enrich, axis=1)], axis=1)
    df["original_title"] = df.original_title.fillna(df.clean_title)
    df["runtime"] = df.runtime.astype("Int64")

    # --- genome matrix aligned with catalogue order
    n_tags = len(gtags)
    idx = {mid: i for i, mid in enumerate(df.movieId)}
    G = np.zeros((len(df), n_tags), dtype=np.float32)
    gsub = genome[genome.movieId.isin(idx)]
    G[gsub.movieId.map(idx).to_numpy(), gsub.tagId.to_numpy() - 1] = gsub.relevance.to_numpy()
    tag_names = gtags.sort_values("tagId").tag.tolist()

    # top themes per movie: high-relevance genome tags that are descriptive (skip actor/franchise noise)
    noisy = {i for i, t in enumerate(tag_names) if re.search(r"^(author:|afi|imdb top|oscar|criterion|tumey|best of|\d{4}$)", t)}
    keep = np.array([i not in noisy for i in range(n_tags)])
    top_themes = []
    for row in G:
        order = np.argsort(-row * keep)[:12]
        top_themes.append([tag_names[i] for i in order if row[i] >= 0.5][:10])
    df["themes"] = top_themes

    # community keywords from free-text user tags (lowercased, frequency >= 3)
    tags["tag"] = tags.tag.astype(str).str.lower().str.strip()
    tags = tags[tags.movieId.isin(idx)]
    kw = tags.groupby("movieId").tag.apply(lambda s: [t for t, c in Counter(s).most_common(15) if c >= 3])
    df["keywords"] = df.movieId.map(kw).map(lambda x: x if isinstance(x, list) else [])

    # --- compact ratings for model training (catalogue movies only)
    r = ratings[ratings.movieId.isin(idx)].copy()
    r["item"] = r.movieId.map(idx).astype("int32")
    r[["userId", "item", "rating", "timestamp"]].to_parquet(PROCESSED_DIR / "ratings_train.parquet", index=False)

    out = df[["movieId", "imdb_id", "tmdbId", "wikidata_id", "clean_title", "original_title", "year", "genre_list",
              "overview", "runtime", "language", "countries", "directors", "cast", "themes", "keywords",
              "num_ratings", "avg_rating", "bayes_rating", "popularity_pct", "poster_url", "wiki_url"]]
    out = out.rename(columns={"movieId": "movie_id", "tmdbId": "tmdb_id", "clean_title": "title", "genre_list": "genres"})
    out.to_parquet(PROCESSED_DIR / "movies.parquet", index=False)
    np.save(PROCESSED_DIR / "genome.npy", G.astype(np.float16))
    (PROCESSED_DIR / "genome_tags.json").write_text(json.dumps(tag_names))

    def miss(col):
        s = out[col]
        if s.dtype == object:
            return float(s.map(lambda v: v is None or (isinstance(v, float) and np.isnan(v)) or (isinstance(v, list) and not v)).mean())
        return float(s.isna().mean())

    report["catalogue"] = {"movies": len(out), "ratings_used": len(r)}
    report["missing_rate"] = {c: round(miss(c), 4) for c in
                              ["year", "genres", "overview", "runtime", "language", "countries", "directors", "cast", "poster_url", "keywords", "themes"]}
    (PROCESSED_DIR / "data_quality.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    build()
