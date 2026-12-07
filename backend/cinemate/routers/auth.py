from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import ACCESS_TOKEN_MINUTES, COOKIE_SECURE, GUEST_ENABLED, GUEST_TTL_HOURS
from ..guest import create_guest
from ..db import get_db
from ..deps import can_match, current_user
from ..models import User
from ..schemas import LoginIn, MeOut, RegisterIn
from ..security import COOKIE_NAME, DUMMY_HASH, create_token, hash_password, rate_limit, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def me_out(user: User) -> MeOut:
    out = MeOut.model_validate(user)
    out.can_match = can_match(user)
    return out


def _set_session(resp: Response, user: User) -> None:
    minutes = min(ACCESS_TOKEN_MINUTES, GUEST_TTL_HOURS * 60) if user.is_guest else ACCESS_TOKEN_MINUTES
    resp.set_cookie(COOKIE_NAME, create_token(user.id, user.token_version, minutes), max_age=minutes * 60,
                    httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/")


@router.post("/register", response_model=MeOut, status_code=201, dependencies=[Depends(rate_limit("register", 10, 600))])
def register(body: RegisterIn, resp: Response, db: Session = Depends(get_db)) -> MeOut:
    email = body.email.lower()
    exists = db.scalar(select(User.id).where(or_(func.lower(User.email) == email, User.username == body.username)))
    if exists:
        # Do not reveal which of the two is taken more precisely than needed for UX
        raise HTTPException(409, "Bu e-posta ya da kullanıcı adı zaten kullanılıyor")
    user = User(email=email, username=body.username, password_hash=hash_password(body.password),
                display_name=body.display_name, birth_date=body.birth_date, avatar="reel-1",
                fav_genres=[], languages=[], countries=[])
    db.add(user)
    db.commit()
    _set_session(resp, user)
    return me_out(user)


@router.post("/login", response_model=MeOut, dependencies=[Depends(rate_limit("login", 10, 300))])
def login(body: LoginIn, resp: Response, db: Session = Depends(get_db)) -> MeOut:
    ident = body.login.strip().lower()
    user = db.scalar(select(User).where(or_(func.lower(User.email) == ident, User.username == ident)))
    if user is None:
        verify_password(body.password, DUMMY_HASH)  # equalise timing so accounts can't be enumerated
        raise HTTPException(401, "E-posta/kullanıcı adı veya şifre hatalı")
    if not verify_password(body.password, user.password_hash) or user.is_guest:
        raise HTTPException(401, "E-posta/kullanıcı adı veya şifre hatalı")
    _set_session(resp, user)
    return me_out(user)


@router.post("/guest", response_model=MeOut, status_code=201, dependencies=[Depends(rate_limit("guest", 5, 3600))])
def guest(resp: Response, db: Session = Depends(get_db)) -> MeOut:
    """Start the no-signup demo: a temporary, sandboxed account (see cinemate/guest.py)."""
    if not GUEST_ENABLED:
        raise HTTPException(404, "Misafir modu kapalı")
    try:
        user = create_guest(db)
    except OverflowError:
        raise HTTPException(503, "Şu anda çok fazla misafir oturumu var. Biraz sonra tekrar dene ya da ücretsiz kayıt ol.") from None
    _set_session(resp, user)
    return me_out(user)


@router.post("/logout", status_code=204)
def logout(resp: Response) -> None:
    resp.delete_cookie(COOKIE_NAME, path="/")


@router.post("/logout-all", status_code=204)
def logout_all(resp: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    user.token_version += 1
    db.commit()
    resp.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user)) -> MeOut:
    return me_out(user)
