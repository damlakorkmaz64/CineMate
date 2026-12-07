"""Profile editing, privacy settings, public profiles, data export and account deletion."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import blocked_ids, catalog, current_user, user_from_token
from ..ml.catalog import Catalog
from ..models import Match, Message, MovieList, RecEvent, Report, SharedWatchlistItem, Swipe, User, UserMovie
from ..schemas import DeleteAccount, MeOut, PasswordChange, PrivacyUpdate, ProfileUpdate
from ..security import COOKIE_NAME, create_token, hash_password, verify_password
from .auth import me_out
from .diary import diary_page, list_out, taste_stats
from .movies import entry_out, movie_card
from .social import profiles, public_user
from ..ml.matching import compatibility
from fastapi import Request

router = APIRouter(prefix="/api", tags=["users"])


@router.patch("/me/profile", response_model=MeOut)
def update_profile(body: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(user, k, v)
    db.commit()
    return me_out(user)


@router.patch("/me/privacy", response_model=MeOut)
def update_privacy(body: PrivacyUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    data = body.model_dump(exclude_unset=True)
    if data.get("discover_enabled") and not me_out(user).can_match:
        raise HTTPException(403, "Arkadaş keşfi 18 yaş ve üzeri kullanıcılara açıktır")
    for k, v in data.items():
        if v is not None:
            setattr(user, k, v)
    db.commit()
    return me_out(user)


@router.post("/me/password", status_code=204)
def change_password(body: PasswordChange, resp: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Mevcut şifre hatalı")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # sign out other sessions
    db.commit()
    resp.set_cookie(COOKIE_NAME, create_token(user.id, user.token_version), httponly=True, samesite="lax", path="/")


@router.get("/me/export")
def export_data(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Machine-readable copy of everything we store about the user (data portability)."""
    entries = db.scalars(select(UserMovie).where(UserMovie.user_id == user.id)).all()
    lists = db.scalars(select(MovieList).where(MovieList.user_id == user.id)).all()
    msgs = db.scalars(select(Message).where(Message.sender_id == user.id)).all()
    return {"profile": me_out(user).model_dump(mode="json"),
            "diary": [{**entry_out(e), "title": e.movie.title} for e in entries],
            "lists": [list_out(x, full=True) for x in lists],
            "messages_sent": [{"match_id": m.match_id, "body": m.body, "created_at": m.created_at.isoformat()} for m in msgs]}


@router.delete("/me", status_code=204)
def delete_account(body: DeleteAccount, resp: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    """Hard-deletes the account and all personal data (diary, lists, swipes, matches, messages)."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Şifre hatalı")
    uid = user.id
    match_ids = db.scalars(select(Match.id).where(or_(Match.user_a == uid, Match.user_b == uid))).all()
    db.execute(delete(Message).where(Message.match_id.in_(match_ids)))
    db.execute(delete(SharedWatchlistItem).where(SharedWatchlistItem.match_id.in_(match_ids)))
    db.execute(delete(Match).where(Match.id.in_(match_ids)))
    db.execute(delete(Swipe).where(or_(Swipe.from_user == uid, Swipe.to_user == uid)))
    db.execute(delete(UserMovie).where(UserMovie.user_id == uid))
    db.execute(delete(RecEvent).where(RecEvent.user_id == uid))
    db.execute(update(Report).where(Report.reporter_id == uid).values(reporter_id=None))
    for lst in db.scalars(select(MovieList).where(MovieList.user_id == uid)).all():
        db.delete(lst)
    db.delete(user)
    db.commit()
    resp.delete_cookie(COOKIE_NAME, path="/")


def _visible_user(db: Session, username: str, viewer: User | None) -> User:
    u = db.scalar(select(User).where(User.username == username.lower()))
    if u is None or (viewer and u.id in blocked_ids(db, viewer.id)):
        raise HTTPException(404, "Kullanıcı bulunamadı")
    return u


def _is_match(db: Session, a: int, b: int) -> bool:
    x, y = (a, b) if a < b else (b, a)
    return db.scalar(select(Match.id).where(Match.user_a == x, Match.user_b == y, Match.active.is_(True))) is not None


@router.get("/users/{username}")
def public_profile(username: str, request: Request, cat: Catalog = Depends(catalog), db: Session = Depends(get_db)) -> dict:
    viewer = user_from_token(db, request.cookies.get(COOKIE_NAME))
    u = _visible_user(db, username, viewer)
    is_self = viewer is not None and viewer.id == u.id
    matched = viewer is not None and _is_match(db, viewer.id, u.id)
    out = {**public_user(u), "is_self": is_self, "is_match": matched, "private": u.profile_private}
    if u.profile_private and not (is_self or matched):
        return out  # private profiles expose only name/avatar
    favs = db.scalars(select(UserMovie).where(UserMovie.user_id == u.id, UserMovie.favorite.is_(True)).limit(12)).all()
    out["favorites"] = [movie_card(e.movie) for e in favs]
    out["lists"] = [list_out(x) for x in db.scalars(select(MovieList).where(MovieList.user_id == u.id, MovieList.is_public.is_(True))).all()]
    out["history_hidden"] = u.hide_history and not is_self
    if not out["history_hidden"]:
        out["stats"] = taste_stats(db, u.id)
        out["recent"] = diary_page(db, u.id, "watched", "recent", 1, 12)["items"]
    if viewer is not None and not is_self:
        p = profiles(db, cat, [viewer, u])
        out["compatibility"] = compatibility(p[viewer.id], p[u.id])["score"]
    return out


@router.get("/users/{username}/diary")
def public_diary(username: str, request: Request, kind: str = Query("watched", pattern="^(watched|favorites|reviews)$"),
                 page: int = Query(1, ge=1, le=500), db: Session = Depends(get_db)) -> dict:
    viewer = user_from_token(db, request.cookies.get(COOKIE_NAME))
    u = _visible_user(db, username, viewer)
    is_self = viewer is not None and viewer.id == u.id
    matched = viewer is not None and _is_match(db, viewer.id, u.id)
    if not is_self and (u.hide_history or (u.profile_private and not matched)):
        raise HTTPException(403, "Bu kullanıcı izleme geçmişini gizliyor")
    return diary_page(db, u.id, kind, "recent", page, 48)
