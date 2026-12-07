from __future__ import annotations

import re

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Text, and_, case, cast, func, select, true
from sqlalchemy.orm import Session

from ..config import poster
from ..posters import poster_credit
from ..db import get_db
from ..deps import catalog, current_user, load_taste, user_from_token
from ..ml.catalog import Catalog
from ..ml.query_parser import fold
from ..ml.recommender import similar_movies
from ..models import Movie, User, UserMovie
from ..schemas import GENRES
from ..security import COOKIE_NAME

router = APIRouter(prefix="/api/movies", tags=["movies"])


def movie_card(m: Movie) -> dict:
    return {"id": m.id, "title": m.title, "year": m.year, "poster_url": poster(m.poster_url), "genres": m.genres,
            "runtime": m.runtime, "rating": round(m.bayes_rating, 2)}


def movie_full(m: Movie) -> dict:
    return {**movie_card(m), "original_title": m.original_title, "overview": m.overview, "language": m.language,
            "countries": m.countries, "directors": m.directors, "cast": m.cast, "themes": m.themes, "keywords": m.keywords[:10],
            "num_ratings": m.num_ratings, "avg_rating": round(m.avg_rating, 2), "imdb_id": m.imdb_id, "tmdb_id": m.tmdb_id,
            "wikidata_id": m.wikidata_id, "wiki_url": m.wiki_url, "popularity_pct": round(m.popularity_pct, 3),
            "poster_credit": poster_credit(m.poster_url)}


def _escape_like(s: str) -> str:
    return re.sub(r"([%_\\])", r"\\\1", s)


@router.get("/search")
def search(q: str = Query("", max_length=100), genre: str | None = Query(None, max_length=20),
           year_min: int | None = Query(None, ge=1880, le=2100), year_max: int | None = Query(None, ge=1880, le=2100),
           sort: str = Query("relevance", pattern="^(relevance|popular|rating|newest|oldest)$"),
           page: int = Query(1, ge=1, le=200), size: int = Query(24, ge=1, le=60), db: Session = Depends(get_db)) -> dict:
    conds = []
    qf = fold(q).strip()
    if qf:
        conds.append(Movie.search_text.like(f"%{_escape_like(qf)}%", escape="\\"))
    if genre:
        if genre not in GENRES:
            raise HTTPException(422, "Geçersiz tür")
        # JSON is stored as text in both SQLite and PostgreSQL ("json" type keeps the input text)
        conds.append(cast(Movie.genres, Text).like(f'%"{genre}"%'))
    if year_min:
        conds.append(Movie.year >= year_min)
    if year_max:
        conds.append(Movie.year <= year_max)
    where = and_(*conds) if conds else true()
    total = db.scalar(select(func.count()).select_from(Movie).where(where))
    if sort == "relevance" and qf:
        starts = case((Movie.search_text.like(f"{_escape_like(qf)}%", escape="\\"), 0), else_=1)
        order = [starts, Movie.num_ratings.desc()]
    else:
        order = {"popular": [Movie.num_ratings.desc()], "rating": [Movie.bayes_rating.desc()], "newest": [Movie.year.desc().nulls_last(), Movie.num_ratings.desc()],
                 "oldest": [Movie.year.asc().nulls_last(), Movie.num_ratings.desc()]}.get(sort, [Movie.num_ratings.desc()])
    rows = db.scalars(select(Movie).where(where).order_by(*order).offset((page - 1) * size).limit(size)).all()
    return {"items": [movie_card(m) for m in rows], "total": total, "page": page, "size": size}


@router.get("/genres")
def genres() -> list[str]:
    return [g for g in GENRES if g != "IMAX"]


@router.get("/onboarding")
def onboarding_pool(cat: Catalog = Depends(catalog), db: Session = Depends(get_db),
                    seed: int = Query(0, ge=0, le=10_000), size: int = Query(36, ge=6, le=60)) -> list[dict]:
    """Well-known, genre/decade-diverse films for the swipe-to-rate onboarding (maximises chance the
    user has seen them, which is what solves cold start quickly)."""
    rng = np.random.default_rng(seed)
    known = np.flatnonzero((cat.pop_pct > 0.93) & (cat.years >= 1960) & (cat.bayes > 3.2))
    picks: list[int] = []
    for g in ["Action", "Comedy", "Drama", "Sci-Fi", "Horror", "Romance", "Animation", "Thriller", "Crime", "Fantasy", "Adventure", "Documentary", "War", "Musical", "Mystery", "Children"]:
        col = cat.genre_index.get(g)
        if col is None:
            continue
        pool = [i for i in known if cat.genre_matrix[i, col] and i not in picks]
        if pool:
            w = cat.num_ratings[pool] / cat.num_ratings[pool].sum()
            picks += list(rng.choice(pool, size=min(3, len(pool)), replace=False, p=w))
    rest = [i for i in known if i not in picks]
    w = cat.num_ratings[rest] / cat.num_ratings[rest].sum()
    picks += list(rng.choice(rest, size=max(0, size - len(picks)), replace=False, p=w))
    rng.shuffle(picks)
    ids = [int(cat.movie_ids[i]) for i in picks[:size]]
    by_id = {m.id: m for m in db.scalars(select(Movie).where(Movie.id.in_(ids))).all()}
    return [movie_card(by_id[i]) for i in ids if i in by_id]


@router.get("/{movie_id}")
def detail(movie_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    m = db.get(Movie, movie_id)
    if m is None:
        raise HTTPException(404, "Film bulunamadı")
    out = movie_full(m)
    user = user_from_token(db, request.cookies.get(COOKIE_NAME))
    if user:
        e = db.scalar(select(UserMovie).where(UserMovie.user_id == user.id, UserMovie.movie_id == movie_id))
        out["my"] = entry_out(e) if e else None
    # community reviews: only from public, non-history-hidden profiles
    rows = db.execute(select(UserMovie, User).join(User, User.id == UserMovie.user_id)
                      .where(UserMovie.movie_id == movie_id, UserMovie.review.is_not(None), UserMovie.review != "",
                             User.profile_private.is_(False), User.hide_history.is_(False),
                             User.is_guest.is_(False))  # guest (sandbox) reviews are never public
                      .order_by(UserMovie.updated_at.desc()).limit(20)).all()
    out["reviews"] = [{"username": u.username, "display_name": u.display_name, "avatar": u.avatar, "rating": e.rating,
                       "review": e.review, "updated_at": e.updated_at.isoformat()} for e, u in rows]
    return out


@router.get("/{movie_id}/similar")
def similar(movie_id: int, request: Request, cat: Catalog = Depends(catalog), db: Session = Depends(get_db)) -> list[dict]:
    idx = cat.id_to_idx.get(movie_id)
    if idx is None:
        raise HTTPException(404, "Film bulunamadı")
    user = user_from_token(db, request.cookies.get(COOKIE_NAME))
    t = load_taste(db, user, cat) if user else None
    return similar_movies(cat, idx, 12, t)


def entry_out(e: UserMovie) -> dict:
    return {"movie_id": e.movie_id, "watched": e.watched, "watched_on": e.watched_on.isoformat() if e.watched_on else None,
            "rating": e.rating, "favorite": e.favorite, "watchlist": e.watchlist, "not_interested": e.not_interested,
            "review": e.review, "updated_at": e.updated_at.isoformat() if e.updated_at else None}


_ = current_user  # re-exported for routers that import from here
