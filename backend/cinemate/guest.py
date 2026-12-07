"""No-signup demo mode ("Kayıt olmadan dene").

A visitor (e.g. someone looking at a portfolio) gets a temporary *guest* account with one click:

  * it is a normal account for the visitor's own diary, onboarding and recommendations, so every feature
    runs on the real code paths (nothing is mocked);
  * it is sandboxed: guests only see, match and message *demo* profiles (built from anonymous MovieLens
    histories and badged "Demo"); real users never see guests and guests never see or reach real users
    through discovery, matching, messaging, blocking or reporting (see ``deps.same_world``);
  * it cannot log in again with a password (the hash is of a random secret that is thrown away) and it
    is deleted with all its data after ``GUEST_TTL_HOURS``.
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from .config import GUEST_MAX_ACTIVE, GUEST_TTL_HOURS
from .models import Match, Message, MovieList, RecEvent, Report, SharedWatchlistItem, Swipe, User, UserMovie

PLACEHOLDER_BIRTH_DATE = date(1970, 1, 1)  # column is NOT NULL; never shown and not used for guests
NO_LOGIN = "!guest-account-no-password-login"


def purge_user(db: Session, uid: int) -> None:
    """Delete a user and every row that belongs to them (same order as the self-service account delete)."""
    match_ids = db.scalars(select(Match.id).where(or_(Match.user_a == uid, Match.user_b == uid))).all()
    if match_ids:
        db.execute(delete(Message).where(Message.match_id.in_(match_ids)))
        db.execute(delete(SharedWatchlistItem).where(SharedWatchlistItem.match_id.in_(match_ids)))
        db.execute(delete(Match).where(Match.id.in_(match_ids)))
    db.execute(delete(Swipe).where(or_(Swipe.from_user == uid, Swipe.to_user == uid)))
    db.execute(delete(UserMovie).where(UserMovie.user_id == uid))
    db.execute(delete(RecEvent).where(RecEvent.user_id == uid))
    db.execute(update(Report).where(Report.reporter_id == uid).values(reporter_id=None))
    db.execute(update(Report).where(Report.reported_id == uid).values(reported_id=None))
    for lst in db.scalars(select(MovieList).where(MovieList.user_id == uid)).all():
        db.delete(lst)
    user = db.get(User, uid)
    if user is not None:
        db.delete(user)


def cleanup_expired(db: Session, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=GUEST_TTL_HOURS)
    ids = db.scalars(select(User.id).where(User.is_guest.is_(True), User.created_at < cutoff)).all()
    for uid in ids:
        purge_user(db, uid)
    if ids:
        db.commit()
    return len(ids)


def active_guests(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.is_guest.is_(True))) or 0


def create_guest(db: Session) -> User:
    cleanup_expired(db)
    if active_guests(db) >= GUEST_MAX_ACTIVE:
        raise OverflowError("guest capacity reached")
    for _ in range(5):
        tag = secrets.token_hex(3)
        username = f"misafir_{tag}"
        if db.scalar(select(User.id).where(User.username == username)) is None:
            break
    user = User(email=f"{username}@guest.invalid", username=username,
                password_hash=NO_LOGIN,  # not an Argon2 hash: verify_password() always fails, no 64 MiB KDF per guest
                display_name=f"Misafir {tag.upper()}", birth_date=PLACEHOLDER_BIRTH_DATE, avatar="reel-1",
                bio="", fav_genres=[], languages=[], countries=[], is_guest=True,
                discover_enabled=True)  # sandboxed: only demo profiles are ever shown
    db.add(user)
    db.commit()
    return user
