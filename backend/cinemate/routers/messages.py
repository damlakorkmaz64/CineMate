"""Messaging between matched users (REST for history/sending, WebSocket for live delivery)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import CORS_ORIGINS
from ..db import SessionLocal, get_db
from ..deps import blocked_ids, current_user, user_from_token
from ..models import Message, Movie, User
from ..realtime import hub
from ..schemas import MessageIn
from ..security import COOKIE_NAME, limiter
from .movies import movie_card
from .social import get_match

router = APIRouter(tags=["messages"])


def msg_out(m: Message, me: int, movie: Movie | None = None) -> dict:
    return {"id": m.id, "match_id": m.match_id, "sender_id": m.sender_id, "mine": m.sender_id == me, "body": m.body,
            "movie": movie_card(movie) if movie else None, "created_at": m.created_at.isoformat(),
            "read": m.read_at is not None}


@router.get("/api/matches/{match_id}/messages")
def history(match_id: int, before: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100),
            user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    m = get_match(db, user, match_id)
    q = select(Message).where(Message.match_id == m.id)
    if before:
        q = q.where(Message.id < before)
    rows = list(reversed(db.scalars(q.order_by(Message.id.desc()).limit(limit)).all()))
    movies = {x.id: x for x in db.scalars(select(Movie).where(Movie.id.in_([r.movie_id for r in rows if r.movie_id]))).all()}
    return [msg_out(r, user.id, movies.get(r.movie_id)) for r in rows]


@router.post("/api/matches/{match_id}/messages", status_code=201)
async def send(match_id: int, body: MessageIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    limiter.check(f"msg:{user.id}", 30, 60)
    m = get_match(db, user, match_id)
    other = m.user_b if m.user_a == user.id else m.user_a
    if other in blocked_ids(db, user.id):
        raise HTTPException(403, "Bu kullanıcıyla mesajlaşamazsın")
    movie = None
    if body.movie_id is not None:
        movie = db.get(Movie, body.movie_id)
        if movie is None:
            raise HTTPException(404, "Film bulunamadı")
    msg = Message(match_id=m.id, sender_id=user.id, body=body.body, movie_id=body.movie_id)
    db.add(msg)
    db.commit()
    await hub.send(other, {"type": "message", "message": msg_out(msg, other, movie)})
    return msg_out(msg, user.id, movie)


@router.post("/api/matches/{match_id}/read", status_code=204)
async def mark_read(match_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    m = get_match(db, user, match_id)
    db.execute(update(Message).where(Message.match_id == m.id, Message.sender_id != user.id, Message.read_at.is_(None))
               .values(read_at=datetime.now(timezone.utc)))
    db.commit()
    await hub.send(m.user_b if m.user_a == user.id else m.user_a, {"type": "read", "match_id": m.id})


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    # Cross-site WebSocket hijacking protection: cookies are sent cross-origin, so check Origin explicitly.
    origin = ws.headers.get("origin")
    host = ws.headers.get("host", "")
    if origin and origin not in CORS_ORIGINS and origin.split("://", 1)[-1] != host:
        await ws.close(code=4403)
        return
    with SessionLocal() as db:
        user = user_from_token(db, ws.cookies.get(COOKIE_NAME))
        uid = user.id if user else None
    if uid is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    await hub.connect(uid, ws)
    try:
        while True:
            data = await asyncio.wait_for(ws.receive_json(), timeout=120)
            if isinstance(data, dict) and data.get("type") == "typing" and isinstance(data.get("match_id"), int):
                with SessionLocal() as db:
                    user = db.get(User, uid)
                    try:
                        m = get_match(db, user, data["match_id"])
                    except HTTPException:
                        continue
                    other = m.user_b if m.user_a == uid else m.user_a
                await hub.send(other, {"type": "typing", "match_id": m.id})
            elif isinstance(data, dict) and data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, RuntimeError):
        pass
    finally:
        await hub.disconnect(uid, ws)
