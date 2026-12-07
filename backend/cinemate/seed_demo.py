"""Optional: seed a *demo community* so friend discovery is usable on a fresh local install.

Each demo profile is built from one real, anonymous MovieLens rater's actual rating history
(their true taste), so matching operates on genuine preference data. Profiles are:
  * flagged is_demo=True and badged "Demo" in the UI,
  * unable to log in (random unusable password hash),
  * never given fabricated reviews or messages.
Remove them at any time with:  python -m cinemate.seed_demo --remove
"""
from __future__ import annotations

import argparse
import secrets
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import delete, select

from .config import PROCESSED_DIR
from .db import SessionLocal
from .main import init_db
from .ml.recommender import GENRE_TR
from .models import Match, Swipe, User, UserMovie

FIRST = ["Ada", "Deniz", "Ece", "Kerem", "Mert", "Zeynep", "Can", "Elif", "Bora", "Selin", "Arda", "Defne", "Emir", "Nil", "Kaan",
         "Lara", "Ozan", "Pelin", "Tuna", "Yaz", "Alex", "Sam", "Noa", "Mila", "Leo", "Iris", "Jonas", "Ines", "Theo", "Maya"]
HANDLE_A = ["gece", "sessiz", "kadraj", "sepya", "neon", "35mm", "jenerik", "matine", "kurgu", "plan", "sahne", "film", "vizyon", "arsiv"]
HANDLE_B = ["kedisi", "gezgini", "avcisi", "kusu", "defteri", "sever", "kurdu", "notlari", "tutkunu", "meraklisi"]


def remove() -> None:
    with SessionLocal() as db:
        ids = db.scalars(select(User.id).where(User.is_demo.is_(True))).all()
        db.execute(delete(Swipe).where(Swipe.from_user.in_(ids) | Swipe.to_user.in_(ids)))
        db.execute(delete(Match).where(Match.user_a.in_(ids) | Match.user_b.in_(ids)))
        db.execute(delete(UserMovie).where(UserMovie.user_id.in_(ids)))
        db.execute(delete(User).where(User.id.in_(ids)))
        db.commit()
    print(f"[demo] removed {len(ids)} demo profiles")


def seed(n: int = 300, seed: int = 7, max_ratings: int = 150) -> None:
    init_db()
    rng = np.random.default_rng(seed)
    movies = pd.read_parquet(PROCESSED_DIR / "movies.parquet", columns=["movie_id", "title", "genres", "num_ratings"])
    # full training ratings locally; in a deployment only the pre-selected demo users' rows are shipped
    full = PROCESSED_DIR / "ratings_train.parquet"
    r = pd.read_parquet(full if full.exists() else PROCESSED_DIR / "demo_ratings.parquet")
    counts = r.userId.value_counts()
    pool = counts[(counts >= 40) & (counts <= 600)].index.to_numpy()
    chosen = rng.choice(pool, n, replace=False)
    sub = r[r.userId.isin(chosen)].sort_values("timestamp")
    hasher_secret = secrets.token_hex(32)
    with SessionLocal() as db:
        existing = set(db.scalars(select(User.username)).all())
        made = 0
        for uid, g in sub.groupby("userId"):
            g = g.tail(max_ratings)
            mids = movies.movie_id.to_numpy()[g.item.to_numpy()]
            ratings = np.clip(np.round(g.rating.to_numpy() * 2) / 2, 1.0, 5.0)
            liked = g.item.to_numpy()[ratings >= 4]
            gen = pd.Series([x for gs in movies.genres.iloc[liked] for x in gs if x != "IMAX"]).value_counts()
            fav_genres = gen.index[:3].tolist()
            top = g.assign(r=ratings).sort_values(["r", "timestamp"], ascending=[False, False])
            fav_items = top[top.r >= 4.5].item.head(5).tolist()
            name = FIRST[int(rng.integers(len(FIRST)))]
            handle = f"{HANDLE_A[int(rng.integers(len(HANDLE_A)))]}_{HANDLE_B[int(rng.integers(len(HANDLE_B)))]}{int(rng.integers(10, 99))}"
            while handle in existing:
                handle += str(int(rng.integers(10)))
            existing.add(handle)
            fav_title = movies.title.iloc[fav_items[0]] if fav_items else None
            gtr = [GENRE_TR.get(x, x).lower() for x in fav_genres[:2]]
            bio = (f"Daha çok {' ve '.join(gtr)} filmleri izliyorum." if gtr else "") + (f" Her zaman favorim: {fav_title}." if fav_title else "")
            age = int(rng.integers(19, 55))
            u = User(email=f"demo-{uid}@demo.cinemate.invalid", username=handle, display_name=name,
                     password_hash=f"!demo-account-no-login${hasher_secret[:16]}", bio=bio.strip(),
                     birth_date=date(date.today().year - age, int(rng.integers(1, 13)), int(rng.integers(1, 28))),
                     avatar=f"reel-{int(rng.integers(1, 13))}", fav_genres=fav_genres, languages=[], countries=[],
                     discover_enabled=True, onboarded=True, is_demo=True,
                     discovery_mode=["mainstream", "balanced", "explorer"][int(rng.integers(3))])
            db.add(u)
            db.flush()
            favs = set(fav_items)
            for item, mid, rt, ts in zip(g.item.to_numpy(), mids, ratings, g.timestamp.to_numpy()):
                db.add(UserMovie(user_id=u.id, movie_id=int(mid), watched=True, rating=float(rt), favorite=int(item) in favs,
                                 watched_on=datetime.fromtimestamp(int(ts), timezone.utc).date()))
            made += 1
        db.commit()
    print(f"[demo] seeded {made} demo profiles from real MovieLens rating histories")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("-n", type=int, default=300)
    a = ap.parse_args()
    remove() if a.remove else seed(a.n)
