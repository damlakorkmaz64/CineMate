"""Film diary: watched log, ratings, reviews, favourites, watchlist, custom lists, taste statistics."""
from __future__ import annotations

from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import poster
from ..db import get_db
from ..deps import current_user
from ..models import Movie, MovieList, MovieListItem, User, UserMovie
from ..schemas import EntryUpdate, ListIn, ListItemIn, OnboardingIn
from .movies import entry_out, movie_card

router = APIRouter(prefix="/api/me", tags=["diary"])
MAX_FAVORITES = 20


def _get_or_create(db: Session, user_id: int, movie_id: int) -> UserMovie:
    if db.get(Movie, movie_id) is None:
        raise HTTPException(404, "Film bulunamadı")
    e = db.scalar(select(UserMovie).where(UserMovie.user_id == user_id, UserMovie.movie_id == movie_id))
    if e is None:
        e = UserMovie(user_id=user_id, movie_id=movie_id)
        db.add(e)
        db.flush()  # make the pending row visible to later lookups in the same request (autoflush is off)
    return e


def apply_update(db: Session, user: User, movie_id: int, body: EntryUpdate) -> UserMovie:
    e = _get_or_create(db, user.id, movie_id)
    data = body.model_dump(exclude_unset=True)
    if "rating" in data:
        e.rating = data["rating"] or None
        if e.rating:
            e.watched = True
    if "watched" in data:
        e.watched = bool(data["watched"])
        if not e.watched:
            e.rating = None
            e.watched_on = None
    if "watched_on" in data:
        if data["watched_on"] and data["watched_on"] > date.today():
            raise HTTPException(422, "İzleme tarihi gelecekte olamaz")
        e.watched_on = data["watched_on"]
    if e.watched and e.watched_on is None:
        e.watched_on = date.today()
    if "favorite" in data:
        if data["favorite"] and not e.favorite:
            n = db.scalar(select(func.count()).select_from(UserMovie).where(UserMovie.user_id == user.id, UserMovie.favorite.is_(True)))
            if n >= MAX_FAVORITES:
                raise HTTPException(422, f"En fazla {MAX_FAVORITES} favori film seçebilirsin")
        e.favorite = bool(data["favorite"])
        if e.favorite:
            e.watched = True
            e.not_interested = False
    if "watchlist" in data:
        e.watchlist = bool(data["watchlist"])
        if e.watchlist:
            e.not_interested = False
    if "not_interested" in data:
        e.not_interested = bool(data["not_interested"])
        if e.not_interested:
            e.watchlist = False
            e.favorite = False
    if e.watched:
        e.watchlist = False  # watched films leave the watchlist automatically
    if "review" in data:
        e.review = data["review"] or None
        if e.review:
            e.watched = True
    return e


@router.put("/movies/{movie_id}")
def update_entry(movie_id: int, body: EntryUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    e = apply_update(db, user, movie_id, body)
    db.commit()
    return entry_out(e)


@router.get("/movies")
def list_entries(kind: str = Query("watched", pattern="^(watched|watchlist|favorites|rated|reviews|not_interested)$"),
                 sort: str = Query("recent", pattern="^(recent|rating|title|year)$"),
                 page: int = Query(1, ge=1, le=500), size: int = Query(48, ge=1, le=100),
                 user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return diary_page(db, user.id, kind, sort, page, size)


def diary_page(db: Session, user_id: int, kind: str, sort: str, page: int, size: int) -> dict:
    cond = {"watched": UserMovie.watched.is_(True), "watchlist": UserMovie.watchlist.is_(True), "favorites": UserMovie.favorite.is_(True),
            "rated": UserMovie.rating.is_not(None), "reviews": UserMovie.review.is_not(None), "not_interested": UserMovie.not_interested.is_(True)}[kind]
    order = {"recent": [UserMovie.watched_on.desc().nulls_last(), UserMovie.updated_at.desc()],
             "rating": [UserMovie.rating.desc().nulls_last()], "title": [Movie.title.asc()], "year": [Movie.year.desc().nulls_last()]}[sort]
    if kind != "watched" and sort == "recent":
        order = [UserMovie.updated_at.desc()]
    base = select(UserMovie).join(Movie, Movie.id == UserMovie.movie_id).where(UserMovie.user_id == user_id, cond)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(*order).offset((page - 1) * size).limit(size)).all()
    return {"items": [{**movie_card(e.movie), "entry": entry_out(e)} for e in rows], "total": total, "page": page}


@router.post("/onboarding")
def onboarding(body: OnboardingIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if len({int(k) for k in body.ratings} | set(body.favorites)) < 5:
        raise HTTPException(422, "Sana iyi öneriler sunabilmemiz için en az 5 film puanla")
    for mid, r in body.ratings.items():
        apply_update(db, user, int(mid), EntryUpdate(rating=r))
    for mid in body.favorites[:MAX_FAVORITES]:
        apply_update(db, user, int(mid), EntryUpdate(favorite=True))
    user.fav_genres = body.fav_genres
    user.discovery_mode = body.discovery_mode
    user.onboarded = True
    db.commit()
    return {"ok": True}


# ---------------- lists
def list_out(lst: MovieList, full: bool = False) -> dict:
    d = {"id": lst.id, "name": lst.name, "description": lst.description, "is_public": lst.is_public, "count": len(lst.items),
         "posters": [poster(i.movie.poster_url) for i in lst.items[:4]]}
    if full:
        d["items"] = [movie_card(i.movie) for i in lst.items]
    return d


@router.get("/lists")
def my_lists(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [list_out(x) for x in db.scalars(select(MovieList).where(MovieList.user_id == user.id).order_by(MovieList.created_at.desc())).all()]


@router.post("/lists", status_code=201)
def create_list(body: ListIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(func.count()).select_from(MovieList).where(MovieList.user_id == user.id)) >= 100:
        raise HTTPException(422, "Liste sınırına ulaştın")
    lst = MovieList(user_id=user.id, name=body.name, description=body.description, is_public=body.is_public)
    db.add(lst)
    db.commit()
    return list_out(lst)


def _own_list(db: Session, user: User, list_id: int) -> MovieList:
    lst = db.get(MovieList, list_id)
    if lst is None or lst.user_id != user.id:
        raise HTTPException(404, "Liste bulunamadı")
    return lst


@router.get("/lists/{list_id}")
def get_list(list_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return list_out(_own_list(db, user, list_id), full=True)


@router.patch("/lists/{list_id}")
def update_list(list_id: int, body: ListIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    lst = _own_list(db, user, list_id)
    lst.name, lst.description, lst.is_public = body.name, body.description, body.is_public
    db.commit()
    return list_out(lst)


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    db.delete(_own_list(db, user, list_id))
    db.commit()


@router.post("/lists/{list_id}/items", status_code=201)
def add_list_item(list_id: int, body: ListItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    lst = _own_list(db, user, list_id)
    if db.get(Movie, body.movie_id) is None:
        raise HTTPException(404, "Film bulunamadı")
    if any(i.movie_id == body.movie_id for i in lst.items):
        return list_out(lst)
    if len(lst.items) >= 500:
        raise HTTPException(422, "Liste en fazla 500 film içerebilir")
    lst.items.append(MovieListItem(movie_id=body.movie_id, position=len(lst.items)))
    db.commit()
    return list_out(lst)


@router.delete("/lists/{list_id}/items/{movie_id}", status_code=204)
def remove_list_item(list_id: int, movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    lst = _own_list(db, user, list_id)
    lst.items = [i for i in lst.items if i.movie_id != movie_id]
    db.commit()


# ---------------- stats
def taste_stats(db: Session, user_id: int) -> dict:
    rows = db.execute(select(UserMovie, Movie).join(Movie, Movie.id == UserMovie.movie_id)
                      .where(UserMovie.user_id == user_id, UserMovie.watched.is_(True))).all()
    genres, decades, directors, actors, langs = Counter(), Counter(), Counter(), Counter(), Counter()
    ratings = Counter()
    minutes = 0
    by_month = Counter()
    for e, m in rows:
        w = 1 + (1 if (e.rating or 0) >= 4 else 0) + (1 if e.favorite else 0)
        genres.update({g: w for g in m.genres if g != "IMAX"})
        if m.year:
            decades[f"{m.year // 10 * 10}"] += 1
        directors.update(m.directors[:2])
        actors.update(m.cast[:4])
        if m.language:
            langs[m.language] += 1
        if e.rating:
            ratings[str(e.rating)] += 1
        minutes += m.runtime or 0
        if e.watched_on:
            by_month[e.watched_on.strftime("%Y-%m")] += 1
    rated = [e.rating for e, _ in rows if e.rating]
    return {
        "watched": len(rows), "rated": len(rated), "avg_rating": round(sum(rated) / len(rated), 2) if rated else None,
        "hours": round(minutes / 60), "favorites": sum(1 for e, _ in rows if e.favorite),
        "top_genres": genres.most_common(8), "decades": sorted(decades.items()), "top_directors": directors.most_common(6),
        "top_actors": actors.most_common(6), "languages": langs.most_common(6),
        "rating_distribution": sorted(ratings.items(), key=lambda x: float(x[0])), "by_month": sorted(by_month.items())[-12:],
    }


@router.get("/stats")
def my_stats(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return taste_stats(db, user.id)
