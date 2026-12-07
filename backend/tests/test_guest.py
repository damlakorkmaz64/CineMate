"""No-signup demo (guest) mode: works on the real code paths, but is sandboxed away from real users."""
from __future__ import annotations

import datetime as dt

from fastapi.testclient import TestClient

from conftest import make_user

FIRST = 1000


def _client(app):
    c = TestClient(app, base_url="http://testserver")
    c.headers.update({"X-Requested-With": "cinemate"})
    return c


def _rate(c, ids, r=5):
    for i in ids:
        assert c.put(f"/api/me/movies/{i}", json={"rating": r}).status_code == 200


def _demo_user(name: str) -> int:
    from cinemate.db import SessionLocal
    from cinemate.models import User, UserMovie
    with SessionLocal() as db:
        d = User(email=f"{name}@demo.cinemate.invalid", username=name, display_name="Demo", password_hash="!x",
                 birth_date=dt.date(1990, 1, 1), discover_enabled=True, is_demo=True, fav_genres=[], languages=[], countries=[])
        db.add(d)
        db.flush()
        for i in range(4, 60, 10):
            db.add(UserMovie(user_id=d.id, movie_id=FIRST + i, rating=5.0, watched=True))
        db.commit()
        return d.id


def _guest(app):
    c = _client(app)
    r = c.post("/api/auth/guest")
    assert r.status_code == 201, r.text
    return c, r.json()


def test_guest_session_is_a_sandboxed_account(client, app_ready):
    g, me = _guest(app_ready)
    assert me["is_guest"] is True and me["can_match"] is True and me["username"].startswith("misafir_")
    assert g.get("/api/auth/me").json()["is_guest"] is True
    # the real features run for guests: diary + recommendations
    _rate(g, [FIRST + i for i in range(4, 60, 10)])
    assert g.post("/api/recommendations", json={"query": "eğlenceli bir film", "limit": 5}).status_code == 200
    # session cookie lives no longer than the guest account
    cookie = next(c for c in g.cookies.jar if c.name == "cinemate_session")
    assert cookie.expires is not None and cookie.expires - dt.datetime.now().timestamp() <= 24 * 3600 + 60


def test_guest_only_sees_and_matches_demo_profiles(client, app_ready):
    demo_id = _demo_user("demo_guestworld")
    real = make_user(client, name="real_rita")  # a real, discoverable user with the same taste
    _rate(client, [FIRST + i for i in range(4, 60, 10)])
    g, me = _guest(app_ready)
    _rate(g, [FIRST + i for i in range(4, 60, 10)])
    deck = g.get("/api/discover", params={"limit": 30}).json()["cards"]
    assert deck and all(c["user"]["is_demo"] for c in deck)
    assert real["id"] not in {c["user"]["id"] for c in deck}
    # cannot reach a real user directly either
    assert g.post("/api/discover/swipe", json={"user_id": real["id"], "liked": True}).status_code == 404
    assert g.post(f"/api/users/{real['id']}/block").status_code == 404
    assert g.post("/api/reports", json={"user_id": real["id"], "reason": "spam"}).status_code == 404
    # ...but matching + messaging with a demo profile works end to end
    r = g.post("/api/discover/swipe", json={"user_id": demo_id, "liked": True}).json()
    assert r["matched"] is True
    assert g.post(f"/api/matches/{r['match_id']}/messages", json={"body": "Merhaba!"}).status_code in (200, 201)
    assert g.get(f"/api/matches/{r['match_id']}/joint").status_code == 200


def test_real_users_never_see_guests(client, app_ready):
    g, me = _guest(app_ready)
    _rate(g, [FIRST + i for i in range(4, 60, 10)])
    assert g.put(f"/api/me/movies/{FIRST + 4}", json={"rating": 5, "review": "misafir yorumu"}).status_code == 200
    make_user(client, name="real_rob")
    _rate(client, [FIRST + i for i in range(4, 60, 10)])
    deck = client.get("/api/discover", params={"limit": 30}).json()["cards"]
    assert me["id"] not in {c["user"]["id"] for c in deck}
    assert client.post("/api/discover/swipe", json={"user_id": me["id"], "liked": True}).status_code == 404
    assert client.get(f"/api/users/{me['username']}").status_code == 404
    assert _client(app_ready).get(f"/api/users/{me['username']}").status_code == 404  # anonymous too
    reviews = client.get(f"/api/movies/{FIRST + 4}").json()["reviews"]
    assert all(r["username"] != me["username"] for r in reviews)
    assert g.get(f"/api/users/{me['username']}").status_code == 200  # own profile still works


def test_guest_cannot_log_in_or_set_password_and_can_delete(client, app_ready):
    g, me = _guest(app_ready)
    assert _client(app_ready).post("/api/auth/login", json={"login": me["username"], "password": "anything1"}).status_code == 401
    assert g.post("/api/me/password", json={"current_password": "x", "new_password": "newpass123"}).status_code == 403
    assert g.request("DELETE", "/api/me", json={"password": ""}).status_code == 204
    assert g.get("/api/auth/me").status_code == 401


def test_expired_guests_are_purged_with_their_data(client, app_ready):
    from cinemate.db import SessionLocal
    from cinemate.guest import cleanup_expired
    from cinemate.models import Match, User, UserMovie
    demo_id = _demo_user("demo_expiry")
    g, me = _guest(app_ready)
    _rate(g, [FIRST + i for i in range(4, 60, 10)])
    assert g.post("/api/discover/swipe", json={"user_id": demo_id, "liked": True}).json()["matched"]
    with SessionLocal() as db:
        assert cleanup_expired(db, now=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)) == 0
        assert cleanup_expired(db, now=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=25)) >= 1
        assert db.get(User, me["id"]) is None
        assert not db.query(UserMovie).filter(UserMovie.user_id == me["id"]).count()
        assert not db.query(Match).filter((Match.user_a == me["id"]) | (Match.user_b == me["id"])).count()
        assert db.get(User, demo_id) is not None  # the demo profile itself stays


def test_guest_creation_is_rate_limited(client, app_ready):
    c = _client(app_ready)
    codes = [c.post("/api/auth/guest").status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429
