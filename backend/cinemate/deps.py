from __future__ import annotations

from datetime import date

from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .config import MIN_MATCH_AGE
from .db import get_db
from .ml.catalog import Catalog, get_catalog
from .ml.recommender import UserTaste
from .models import Block, User, UserMovie
from .security import COOKIE_NAME, decode_token


def user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    user = db.get(User, int(payload["sub"]))
    if user is None or user.token_version != payload.get("tv"):
        return None
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    auth = request.headers.get("Authorization", "")
    if not token and auth.startswith("Bearer "):
        token = auth[7:]
    user = user_from_token(db, token)
    if user is None:
        raise HTTPException(401, "Oturum açmanız gerekiyor")
    return user


def catalog() -> Catalog:
    return get_catalog()


def age(user: User) -> int:
    t = date.today()
    b = user.birth_date
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def can_match(user: User) -> bool:
    # Guests never meet real people (they only see demo profiles), so the 18+ gate that protects real
    # users does not apply to them; their birth_date is a placeholder that is never shown.
    return bool(user.is_guest) or age(user) >= MIN_MATCH_AGE


def same_world(a: User, b: User) -> bool:
    """Isolation between the guest sandbox and real users. Guests may only interact with demo profiles;
    real users never see, match or message guests."""
    if a.is_guest or b.is_guest:
        return a.id == b.id or (a.is_guest and b.is_demo) or (b.is_guest and a.is_demo)
    return True


def blocked_ids(db: Session, user_id: int) -> set[int]:
    rows = db.execute(select(Block.blocker_id, Block.blocked_id).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id))).all()
    return {b if a == user_id else a for a, b in rows}


def load_taste(db: Session, user: User, cat: Catalog) -> UserTaste:
    t = UserTaste(fav_genres=list(user.fav_genres or []), languages=list(user.languages or []), discovery_mode=user.discovery_mode)
    rows = db.execute(select(UserMovie.movie_id, UserMovie.rating, UserMovie.watched, UserMovie.favorite, UserMovie.not_interested)
                      .where(UserMovie.user_id == user.id)).all()
    for mid, rating, watched, fav, ni in rows:
        i = cat.id_to_idx.get(mid)
        if i is None:
            continue
        if rating:
            t.ratings[i] = float(rating)
        if watched or rating:
            t.watched.add(i)
        if fav:
            t.favorites.add(i)
        if ni:
            t.not_interested.add(i)
    return t
