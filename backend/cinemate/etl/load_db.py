"""Step 6: upsert the processed catalogue into the application database (idempotent; keeps user data)."""
from __future__ import annotations

import math

import pandas as pd
from sqlalchemy import select

from ..config import PROCESSED_DIR
from ..db import SessionLocal
from ..main import init_db
from ..ml.query_parser import fold
from ..models import Movie


def _nn(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if v is pd.NA:
        return None
    return v


def load() -> int:
    init_db()
    df = pd.read_parquet(PROCESSED_DIR / "movies.parquet")
    with SessionLocal() as db:
        existing = {m.id: m for m in db.scalars(select(Movie)).all()}
        for idx, r in enumerate(df.itertuples(index=False)):
            vals = dict(
                idx=idx, imdb_id=r.imdb_id, tmdb_id=_nn(r.tmdb_id) and int(r.tmdb_id), wikidata_id=_nn(r.wikidata_id),
                title=r.title, original_title=_nn(r.original_title), year=_nn(r.year) and int(r.year),
                genres=list(r.genres), overview=_nn(r.overview), runtime=_nn(r.runtime) and int(r.runtime),
                language=_nn(r.language), countries=list(r.countries), directors=list(r.directors), cast=list(r.cast),
                themes=list(r.themes), keywords=list(r.keywords), num_ratings=int(r.num_ratings), avg_rating=float(r.avg_rating),
                bayes_rating=float(r.bayes_rating), popularity_pct=float(r.popularity_pct), poster_url=_nn(r.poster_url),
                wiki_url=_nn(r.wiki_url),
                search_text=" | ".join(dict.fromkeys(fold(x) for x in [r.title, _nn(r.original_title) or ""] if x)),
            )
            m = existing.get(int(r.movie_id))
            if m is None:
                db.add(Movie(id=int(r.movie_id), **vals))
            else:
                for k, v in vals.items():
                    setattr(m, k, v)
        # idx must stay unique: clear stale rows that left the catalogue
        stale = set(existing) - set(int(x) for x in df.movie_id)
        for mid in stale:
            existing[mid].idx = -mid
        db.commit()
    print(f"[load_db] {len(df)} movies upserted")
    return len(df)


if __name__ == "__main__":
    load()
