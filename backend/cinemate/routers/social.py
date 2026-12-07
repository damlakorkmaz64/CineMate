"""Friend discovery (swipe cards), matches, joint recommendations, shared watchlist, blocking and reports."""
from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..config import DEMO_AUTO_LIKE
from ..db import get_db
from ..deps import blocked_ids, can_match, catalog, current_user, load_taste, same_world
from ..ml.catalog import Catalog
from ..ml.matching import TasteProfile, build_profile, compatibility, explain
from ..ml.recommender import UserTaste, joint_recommend
from ..models import Block, Match, Movie, Report, SharedWatchlistItem, Swipe, User, UserMovie
from ..realtime import hub
from ..schemas import ReportIn, SharedItemIn, SwipeIn
from ..security import rate_limit
from .movies import movie_card

router = APIRouter(prefix="/api", tags=["social"])

_cache: dict[int, tuple[tuple, TasteProfile]] = {}
_cache_lock = threading.Lock()


def _versions(db: Session, ids: list[int]) -> dict[int, tuple]:
    rows = db.execute(select(UserMovie.user_id, func.count(), func.max(UserMovie.updated_at))
                      .where(UserMovie.user_id.in_(ids)).group_by(UserMovie.user_id)).all()
    return {u: (c, str(m)) for u, c, m in rows}


def profiles(db: Session, cat: Catalog, users: list[User]) -> dict[int, TasteProfile]:
    """Taste profiles with a version-keyed cache (invalidated whenever a user's diary changes)."""
    ver = _versions(db, [u.id for u in users])
    out, missing = {}, []
    for u in users:
        v = (ver.get(u.id, (0, "")), tuple(u.fav_genres or []))
        hit = _cache.get(u.id)
        if hit and hit[0] == v:
            out[u.id] = hit[1]
        else:
            missing.append((u, v))
    if missing:
        ids = [u.id for u, _ in missing]
        tastes = {u.id: UserTaste(fav_genres=list(u.fav_genres or []), discovery_mode=u.discovery_mode) for u, _ in missing}
        for uid, mid, rating, watched, fav, ni in db.execute(
                select(UserMovie.user_id, UserMovie.movie_id, UserMovie.rating, UserMovie.watched, UserMovie.favorite, UserMovie.not_interested)
                .where(UserMovie.user_id.in_(ids))).all():
            i = cat.id_to_idx.get(mid)
            if i is None:
                continue
            t = tastes[uid]
            if rating:
                t.ratings[i] = float(rating)
            if watched or rating:
                t.watched.add(i)
            if fav:
                t.favorites.add(i)
            if ni:
                t.not_interested.add(i)
        with _cache_lock:
            for u, v in missing:
                p = build_profile(cat, tastes[u.id])
                _cache[u.id] = (v, p)
                out[u.id] = p
    return out


def _require_matching(user: User) -> None:
    if not can_match(user):
        raise HTTPException(403, "Arkadaş keşfi 18 yaş ve üzeri kullanıcılara açıktır")
    if not user.discover_enabled:
        raise HTTPException(409, "Arkadaş keşfi kapalı. Ayarlar'dan açabilirsin.")


def public_user(u: User) -> dict:
    """Only non-sensitive fields ever leave the server (no email, birth date, exact age)."""
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "avatar": u.avatar, "bio": u.bio,
            "fav_genres": u.fav_genres or [], "is_demo": u.is_demo}


def card(cat: Catalog, me: TasteProfile, other_user: User, other: TasteProfile) -> dict:
    comp = compatibility(me, other)
    favs = sorted(other.taste.favorites, key=lambda i: -cat.num_ratings[i])[:4]
    if len(favs) < 4:
        top = sorted((i for i, r in other.taste.ratings.items() if r >= 4.5 and i not in favs), key=lambda i: -cat.num_ratings[i])
        favs += top[: 4 - len(favs)]
    common_watched = sorted(me.taste.seen & other.taste.seen, key=lambda i: -cat.num_ratings[i])
    common_favs = sorted(me.taste.favorites & other.taste.favorites, key=lambda i: -cat.num_ratings[i])
    hidden = other_user.hide_history
    return {
        "user": public_user(other_user),
        "compatibility": comp["score"], "confidence": comp["confidence"],
        "reasons": explain(cat, me, other, comp),
        "favorites": [cat.movie_brief(i) for i in favs],
        "common_watched_count": len(common_watched),
        "common_watched": [] if hidden else [cat.movie_brief(i) for i in common_watched[:6]],
        "common_favorites": [cat.movie_brief(i) for i in common_favs[:4]],
        "top_themes": other.top_tags[:5],
        "history_hidden": hidden,
    }


@router.get("/discover")
def discover(limit: int = Query(10, ge=1, le=30), user: User = Depends(current_user), cat: Catalog = Depends(catalog),
             db: Session = Depends(get_db)) -> dict:
    _require_matching(user)
    swiped = set(db.scalars(select(Swipe.to_user).where(Swipe.from_user == user.id)).all())
    exclude = swiped | blocked_ids(db, user.id) | {user.id}
    pool = select(User).where(User.discover_enabled.is_(True))
    # guest sandbox: guests only ever see demo profiles; real users never see guests
    pool = pool.where(User.is_demo.is_(True)) if user.is_guest else pool.where(User.is_guest.is_(False))
    cands = [u for u in db.scalars(pool).all() if u.id not in exclude and can_match(u)]
    if not cands:
        return {"cards": [], "remaining": 0}
    profs = profiles(db, cat, [user] + cands)
    me = profs[user.id]
    scored = []
    for u in cands:
        p = profs[u.id]
        if p.size < 3:
            continue
        scored.append((compatibility(me, p)["exact"], u))
    scored.sort(key=lambda x: -x[0])
    # mostly best matches, plus a little exploration so the deck is not an echo chamber
    head = scored[: max(1, int(limit * 0.8))]
    tail = scored[len(head):]
    explore = tail[:: max(1, len(tail) // max(1, limit - len(head)))][: limit - len(head)] if tail else []
    deck = head + explore
    return {"cards": [card(cat, me, u, profs[u.id]) for _, u in deck], "remaining": len(scored)}


def _pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def get_match(db: Session, user: User, match_id: int) -> Match:
    m = db.get(Match, match_id)
    if m is None or user.id not in (m.user_a, m.user_b) or not m.active:
        raise HTTPException(404, "Eşleşme bulunamadı")
    return m


def _create_match(db: Session, cat: Catalog, a: User, b: User) -> Match:
    ua, ub = _pair(a.id, b.id)
    m = db.scalar(select(Match).where(Match.user_a == ua, Match.user_b == ub))
    profs = profiles(db, cat, [a, b])
    score = compatibility(profs[a.id], profs[b.id])["score"]
    if m is None:
        m = Match(user_a=ua, user_b=ub, compatibility=score)
        db.add(m)
    else:
        m.active, m.compatibility = True, score
    db.flush()
    return m


@router.post("/discover/swipe", dependencies=[Depends(rate_limit("swipe", 120, 60))])
async def swipe(body: SwipeIn, user: User = Depends(current_user), cat: Catalog = Depends(catalog), db: Session = Depends(get_db)) -> dict:
    _require_matching(user)
    other = db.get(User, body.user_id)
    if other is None or other.id == user.id or not other.discover_enabled or not can_match(other) or other.id in blocked_ids(db, user.id)             or not same_world(user, other):
        raise HTTPException(404, "Kullanıcı bulunamadı")
    s = db.scalar(select(Swipe).where(Swipe.from_user == user.id, Swipe.to_user == other.id))
    if s is None:
        db.add(Swipe(from_user=user.id, to_user=other.id, liked=body.liked))
    else:
        s.liked = body.liked
    matched = None
    if body.liked:
        back = db.scalar(select(Swipe).where(Swipe.from_user == other.id, Swipe.to_user == user.id, Swipe.liked.is_(True)))
        if back is None and other.is_demo and DEMO_AUTO_LIKE:
            # Demo community profiles answer automatically when taste is genuinely compatible (documented behaviour).
            profs = profiles(db, cat, [user, other])
            if compatibility(profs[user.id], profs[other.id])["score"] >= 55:
                back = Swipe(from_user=other.id, to_user=user.id, liked=True)
                db.add(back)
        if back is not None:
            matched = _create_match(db, cat, user, other)
    db.commit()
    if matched:
        payload = {"type": "match", "match_id": matched.id}
        await hub.send(other.id, {**payload, "user": public_user(user)})
        return {"matched": True, "match_id": matched.id, "user": public_user(other), "compatibility": matched.compatibility}
    return {"matched": False}


@router.get("/matches")
def matches(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    from ..models import Message
    rows = db.scalars(select(Match).where(or_(Match.user_a == user.id, Match.user_b == user.id), Match.active.is_(True))
                      .order_by(Match.created_at.desc())).all()
    out = []
    for m in rows:
        other = db.get(User, m.user_b if m.user_a == user.id else m.user_a)
        last = db.scalar(select(Message).where(Message.match_id == m.id).order_by(Message.created_at.desc()).limit(1))
        unread = db.scalar(select(func.count()).select_from(Message).where(Message.match_id == m.id, Message.sender_id != user.id, Message.read_at.is_(None)))
        out.append({"id": m.id, "user": public_user(other), "compatibility": round(m.compatibility), "created_at": m.created_at.isoformat(),
                    "last_message": None if last is None else {"body": last.body[:120], "mine": last.sender_id == user.id, "created_at": last.created_at.isoformat()},
                    "unread": unread})
    out.sort(key=lambda x: (x["last_message"] or {}).get("created_at") or x["created_at"], reverse=True)
    return out


@router.get("/matches/{match_id}")
def match_detail(match_id: int, user: User = Depends(current_user), cat: Catalog = Depends(catalog), db: Session = Depends(get_db)) -> dict:
    m = get_match(db, user, match_id)
    other = db.get(User, m.user_b if m.user_a == user.id else m.user_a)
    profs = profiles(db, cat, [user, other])
    return {"id": m.id, **card(cat, profs[user.id], other, profs[other.id])}


@router.delete("/matches/{match_id}", status_code=204)
def unmatch(match_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    m = get_match(db, user, match_id)
    m.active = False
    db.commit()


@router.get("/matches/{match_id}/joint")
def joint(match_id: int, q: str | None = Query(None, max_length=300), user: User = Depends(current_user), cat: Catalog = Depends(catalog),
          db: Session = Depends(get_db)) -> dict:
    m = get_match(db, user, match_id)
    other = db.get(User, m.user_b if m.user_a == user.id else m.user_a)
    res = joint_recommend(cat, load_taste(db, user, cat), load_taste(db, other, cat), ("Sen", other.display_name), k=12, query=q)
    return {**res, "partner": public_user(other)}


@router.get("/matches/{match_id}/watchlist")
def shared_list(match_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    m = get_match(db, user, match_id)
    rows = db.scalars(select(SharedWatchlistItem).where(SharedWatchlistItem.match_id == m.id).order_by(SharedWatchlistItem.created_at.desc())).all()
    return [{**movie_card(r.movie), "added_by_me": r.added_by == user.id, "watched": r.watched} for r in rows]


@router.post("/matches/{match_id}/watchlist", status_code=201)
async def shared_add(match_id: int, body: SharedItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = get_match(db, user, match_id)
    if db.get(Movie, body.movie_id) is None:
        raise HTTPException(404, "Film bulunamadı")
    exists = db.scalar(select(SharedWatchlistItem).where(SharedWatchlistItem.match_id == m.id, SharedWatchlistItem.movie_id == body.movie_id))
    if exists is None:
        db.add(SharedWatchlistItem(match_id=m.id, movie_id=body.movie_id, added_by=user.id))
        db.commit()
        await hub.send(m.user_b if m.user_a == user.id else m.user_a, {"type": "watchlist", "match_id": m.id})
    return {"ok": True}


@router.patch("/matches/{match_id}/watchlist/{movie_id}")
def shared_toggle(match_id: int, movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = get_match(db, user, match_id)
    it = db.scalar(select(SharedWatchlistItem).where(SharedWatchlistItem.match_id == m.id, SharedWatchlistItem.movie_id == movie_id))
    if it is None:
        raise HTTPException(404, "Film ortak listede değil")
    it.watched = not it.watched
    db.commit()
    return {"watched": it.watched}


@router.delete("/matches/{match_id}/watchlist/{movie_id}", status_code=204)
def shared_remove(match_id: int, movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    m = get_match(db, user, match_id)
    it = db.scalar(select(SharedWatchlistItem).where(SharedWatchlistItem.match_id == m.id, SharedWatchlistItem.movie_id == movie_id))
    if it is not None:
        db.delete(it)
        db.commit()


# ---------------- safety
@router.post("/users/{user_id}/block", status_code=204)
def block(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    target = db.get(User, user_id)
    if user_id == user.id or target is None or not same_world(user, target):
        raise HTTPException(404, "Kullanıcı bulunamadı")
    if db.scalar(select(Block).where(Block.blocker_id == user.id, Block.blocked_id == user_id)) is None:
        db.add(Block(blocker_id=user.id, blocked_id=user_id))
    ua, ub = _pair(user.id, user_id)
    m = db.scalar(select(Match).where(and_(Match.user_a == ua, Match.user_b == ub)))
    if m is not None:
        m.active = False
    db.commit()


@router.delete("/users/{user_id}/block", status_code=204)
def unblock(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    b = db.scalar(select(Block).where(Block.blocker_id == user.id, Block.blocked_id == user_id))
    if b is not None:
        db.delete(b)
        db.commit()


@router.get("/me/blocks")
def my_blocks(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(User).join(Block, Block.blocked_id == User.id).where(Block.blocker_id == user.id)).scalars().all()
    return [public_user(u) for u in rows]


@router.post("/reports", status_code=201, dependencies=[Depends(rate_limit("report", 10, 3600))])
def report(body: ReportIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    target = db.get(User, body.user_id)
    if body.user_id == user.id or target is None or not same_world(user, target):
        raise HTTPException(404, "Kullanıcı bulunamadı")
    db.add(Report(reporter_id=user.id, reported_id=body.user_id, reason=body.reason, details=body.details))
    db.commit()
    return {"ok": True, "message": "Şikâyetin alındı. Güvenliğin için bu kişiyi engellemeyi de düşünebilirsin."}
