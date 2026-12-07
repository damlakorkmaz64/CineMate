from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import catalog, current_user, load_taste
from ..ml.catalog import Catalog
from ..ml.recommender import Filters, recommend
from ..models import Movie, RecEvent, User
from ..schemas import FeedbackIn, RecommendIn
from ..security import rate_limit

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


@router.post("", dependencies=[Depends(rate_limit("recs", 60, 60))])
def get_recommendations(body: RecommendIn, user: User = Depends(current_user), cat: Catalog = Depends(catalog),
                        db: Session = Depends(get_db)) -> dict:
    t0 = time.perf_counter()
    taste = load_taste(db, user, cat)
    f = Filters(genres=body.genres, exclude_genres=body.exclude_genres, year_min=body.year_min, year_max=body.year_max,
                runtime_min=body.runtime_min, runtime_max=body.runtime_max, languages=body.languages, min_rating=body.min_rating,
                include_watched=body.include_watched, hidden_gems=body.hidden_gems)
    res = recommend(cat, taste, body.query, f, k=body.limit, offset=body.offset)
    res["took_ms"] = int((time.perf_counter() - t0) * 1000)
    res["profile_size"] = len(taste.seen | taste.favorites)
    return res


@router.get("/home")
def home(user: User = Depends(current_user), cat: Catalog = Depends(catalog), db: Session = Depends(get_db)) -> dict:
    """Rows for the home screen: personal picks, hidden gems, and 'because you liked X'."""
    taste = load_taste(db, user, cat)
    rows = [{"key": "for_you", "title": "Senin için seçtiklerimiz", "items": recommend(cat, taste, None, Filters(), k=18)["items"]}]
    gems = recommend(cat, taste, None, Filters(hidden_gems=True), k=12)["items"]
    if gems:
        rows.append({"key": "gems", "title": "Gözden kaçmış cevherler", "items": gems})
    seeds = sorted(taste.liked, key=lambda i: -(taste.ratings.get(i, 4.5) + (0.5 if i in taste.favorites else 0)))[:2]
    for s in seeds:
        from ..ml.recommender import similar_movies
        items = [m for m in similar_movies(cat, s, 16, taste) if cat.id_to_idx[m["id"]] not in taste.seen][:12]
        if items:
            rows.append({"key": f"because_{int(cat.movie_ids[s])}", "title": f"“{cat.titles[s]}” sevdiysen", "items": items})
    return {"rows": rows, "profile_size": len(taste.seen | taste.favorites)}


@router.post("/feedback", status_code=204, dependencies=[Depends(rate_limit("feedback", 240, 60))])
def feedback(body: FeedbackIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    if db.get(Movie, body.movie_id) is None:
        raise HTTPException(404, "Film bulunamadı")
    db.add(RecEvent(user_id=user.id, movie_id=body.movie_id, event=body.event, query=body.query))
    db.commit()
