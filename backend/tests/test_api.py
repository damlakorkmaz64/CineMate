"""API integration tests: auth, validation, diary, recommendations, discovery/match/messaging, safety, privacy."""
from __future__ import annotations

from fastapi.testclient import TestClient

from conftest import make_user

FIRST = 1000  # fixture movie ids start here


def login_as(app, login):
    c = TestClient(app, base_url="http://testserver")
    c.headers.update({"X-Requested-With": "cinemate"})
    r = c.post("/api/auth/login", json={"login": login, "password": "secret123A"})
    assert r.status_code == 200, r.text
    return c


# ---------------- auth
def test_register_login_logout_me(client):
    u = make_user(client, discover=False)
    assert "password_hash" not in u and u["can_match"] is True
    assert client.get("/api/auth/me").json()["username"] == u["username"]
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/login", json={"login": u["email"].upper(), "password": "secret123A"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_register_validation(client):
    base = {"email": "v@example.com", "username": "valid_name", "password": "secret123A", "display_name": "V", "birth_date": "1990-01-01"}
    for patch in ({"password": "short1"}, {"password": "lettersonly"}, {"username": "bad name!"}, {"email": "not-an-email"},
                  {"birth_date": "2020-01-01"}, {"display_name": "   "}):
        r = client.post("/api/auth/register", json={**base, **patch})
        assert r.status_code == 422, patch
        assert isinstance(r.json()["detail"], str)
    assert client.post("/api/auth/register", json=base).status_code == 201
    assert client.post("/api/auth/register", json={**base, "username": "other"}).status_code == 409


def test_login_wrong_password_and_rate_limit(client):
    u = make_user(client, discover=False)
    codes = [client.post("/api/auth/login", json={"login": u["username"], "password": "nope12345"}).status_code for _ in range(12)]
    assert codes[0] == 401 and 429 in codes


def test_unauthenticated_access_denied(client):
    client.cookies.clear()
    for method, path in (("get", "/api/me/movies"), ("post", "/api/recommendations"), ("get", "/api/discover"), ("get", "/api/matches")):
        assert getattr(client, method)(path, **({"json": {}} if method == "post" else {})).status_code == 401


def test_csrf_header_required(app_ready):
    c = TestClient(app_ready, base_url="http://testserver")
    r = c.post("/api/auth/register", json={})
    assert r.status_code == 403


def test_tampered_cookie_rejected(client):
    make_user(client, discover=False)
    client.cookies.set("cinemate_session", client.cookies.get("cinemate_session")[:-3] + "abc")
    assert client.get("/api/auth/me").status_code == 401


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]


# ---------------- movies & diary
def test_search_and_sql_injection_is_inert(client):
    r = client.get("/api/movies/search", params={"q": "interstellar"})
    assert r.json()["items"][0]["title"] == "Interstellar"
    r = client.get("/api/movies/search", params={"q": "' OR 1=1 --"})
    assert r.status_code == 200 and r.json()["total"] == 0
    r = client.get("/api/movies/search", params={"q": "%"})
    assert r.json()["total"] == 0  # LIKE wildcards are escaped
    assert client.get("/api/movies/search", params={"genre": "DROP TABLE"}).status_code == 422


def test_movie_detail_and_similar(client):
    d = client.get(f"/api/movies/{FIRST}").json()
    assert d["title"] == "Interstellar" and "reviews" in d
    assert len(client.get(f"/api/movies/{FIRST}/similar").json()) > 0
    assert client.get("/api/movies/999999").status_code == 404


def test_diary_flow(client):
    make_user(client, discover=False)
    m = FIRST + 5
    assert client.put(f"/api/me/movies/{m}", json={"watchlist": True}).json()["watchlist"] is True
    e = client.put(f"/api/me/movies/{m}", json={"rating": 4.5, "review": "<script>alert(1)</script> harika"}).json()
    assert e["watched"] and not e["watchlist"] and e["rating"] == 4.5
    # stored verbatim, returned as JSON data (React renders it as text => no XSS)
    assert e["review"].startswith("<script>")
    assert client.put(f"/api/me/movies/{m}", json={"rating": 3.3}).status_code == 422
    assert client.put(f"/api/me/movies/{m}", json={"rating": 6}).status_code == 422
    assert client.put(f"/api/me/movies/{m}", json={"favorite": True}).json()["favorite"]
    assert client.get("/api/me/movies", params={"kind": "favorites"}).json()["total"] == 1
    assert client.get("/api/me/movies", params={"kind": "watched"}).json()["total"] == 1
    stats = client.get("/api/me/stats").json()
    assert stats["watched"] == 1 and stats["avg_rating"] == 4.5


def test_lists(client):
    make_user(client, discover=False)
    lst = client.post("/api/me/lists", json={"name": "Pazar klasikleri"}).json()
    client.post(f"/api/me/lists/{lst['id']}/items", json={"movie_id": FIRST})
    client.post(f"/api/me/lists/{lst['id']}/items", json={"movie_id": FIRST})  # idempotent
    full = client.get(f"/api/me/lists/{lst['id']}").json()
    assert full["count"] == 1 and full["items"][0]["id"] == FIRST
    client.delete(f"/api/me/lists/{lst['id']}/items/{FIRST}")
    assert client.get(f"/api/me/lists/{lst['id']}").json()["count"] == 0


def test_onboarding_and_recommendations(client):
    make_user(client, discover=False)
    assert client.post("/api/me/onboarding", json={"ratings": {str(FIRST): 5}}).status_code == 422
    ratings = {str(FIRST + i): 5 for i in range(4, 40, 10)} | {str(FIRST + 2): 4}
    r = client.post("/api/me/onboarding", json={"ratings": ratings, "favorites": [FIRST], "fav_genres": ["Sci-Fi"]})
    assert r.status_code == 200 and client.get("/api/auth/me").json()["onboarded"]
    # regression: a film that is both rated and favourited in the same request must not be inserted twice
    r = client.post("/api/me/onboarding", json={"ratings": {str(FIRST + 70): 5, str(FIRST + 71): 4, str(FIRST + 72): 4, str(FIRST + 73): 3, str(FIRST + 74): 5},
                                                "favorites": [FIRST + 70]})
    assert r.status_code == 200, r.text
    # a favourite counts once: 4 unique films is still too few
    assert client.post("/api/me/onboarding", json={"ratings": {str(FIRST + i): 4 for i in range(80, 84)}, "favorites": [FIRST + 80]}).status_code == 422
    res = client.post("/api/recommendations", json={"query": "iki saatten kısa bilim kurgu", "limit": 5}).json()
    assert res["items"] and all("Sci-Fi" in m["genres"] and m["runtime"] <= 120 for m in res["items"])
    watched = {int(k) for k in ratings} | {FIRST}
    assert not watched & {m["id"] for m in res["items"]}
    home = client.get("/api/recommendations/home").json()
    assert home["rows"] and home["rows"][0]["items"]
    assert client.post("/api/recommendations/feedback", json={"movie_id": FIRST + 7, "event": "opened"}).status_code == 204
    assert client.post("/api/recommendations", json={"query": "x" * 301}).status_code == 422


# ---------------- discovery, matching, messaging
def _rate(c, ids, r=5):
    for i in ids:
        assert c.put(f"/api/me/movies/{i}", json={"rating": r}).status_code == 200


def test_underage_cannot_use_discovery(client):
    u = make_user(client, adult=False)
    assert u["can_match"] is False
    assert client.patch("/api/me/privacy", json={"discover_enabled": True}).status_code == 403
    assert client.get("/api/discover").status_code == 403


def test_discovery_is_opt_in(client, app_ready):
    make_user(client, discover=False)
    assert client.get("/api/discover").status_code == 409


def test_full_match_and_message_flow(client, app_ready):
    a = make_user(client, name="alice_match")
    _rate(client, [FIRST + i for i in range(4, 60, 10)])
    b_client = TestClient(app_ready, base_url="http://testserver")
    b_client.headers.update({"X-Requested-With": "cinemate"})
    b = make_user(b_client, name="bob_match")
    _rate(b_client, [FIRST + i for i in range(4, 60, 10)])
    deck = client.get("/api/discover").json()["cards"]
    card = next(c for c in deck if c["user"]["id"] == b["id"])
    assert 0 <= card["compatibility"] <= 100 and card["reasons"] and "email" not in card["user"] and "birth_date" not in card["user"]
    assert card["common_watched_count"] >= 5
    assert client.post("/api/discover/swipe", json={"user_id": b["id"], "liked": True}).json()["matched"] is False
    # no messaging before mutual like
    assert client.get("/api/matches").json() == []
    r = b_client.post("/api/discover/swipe", json={"user_id": a["id"], "liked": True}).json()
    assert r["matched"] is True
    mid = r["match_id"]
    # already-swiped users leave the deck
    assert all(c["user"]["id"] != b["id"] for c in client.get("/api/discover").json()["cards"])
    # messaging (+ websocket push)
    with b_client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
        sent = client.post(f"/api/matches/{mid}/messages", json={"body": "Merhaba! Hangi filmi izleyelim?", "movie_id": FIRST}).json()
        assert sent["mine"] and sent["movie"]["id"] == FIRST
        pushed = ws.receive_json()
        assert pushed["type"] == "message" and pushed["message"]["body"].startswith("Merhaba")
    hist = b_client.get(f"/api/matches/{mid}/messages").json()
    assert len(hist) == 1 and not hist[0]["mine"]
    # timestamps are serialized timezone-aware (regression: SQLite dropped tzinfo -> clients misread as local time)
    assert hist[0]["created_at"].endswith("+00:00")
    assert b_client.get("/api/matches").json()[0]["unread"] == 1
    b_client.post(f"/api/matches/{mid}/read")
    assert b_client.get("/api/matches").json()[0]["unread"] == 0
    # joint recommendations exclude what either has seen
    joint = client.get(f"/api/matches/{mid}/joint").json()
    seen = {FIRST + i for i in range(4, 60, 10)}
    assert joint["items"] and not seen & {m["id"] for m in joint["items"]}
    client.post(f"/api/matches/{mid}/watchlist", json={"movie_id": joint["items"][0]["id"]})
    assert b_client.get(f"/api/matches/{mid}/watchlist").json()[0]["added_by_me"] is False
    # a third user cannot read the conversation
    c3 = TestClient(app_ready, base_url="http://testserver")
    c3.headers.update({"X-Requested-With": "cinemate"})
    make_user(c3, name="eve_snoop")
    assert c3.get(f"/api/matches/{mid}/messages").status_code == 404
    assert c3.post(f"/api/matches/{mid}/messages", json={"body": "hi"}).status_code == 404
    # empty / oversized messages rejected
    assert client.post(f"/api/matches/{mid}/messages", json={"body": "   "}).status_code == 422
    assert client.post(f"/api/matches/{mid}/messages", json={"body": "x" * 2001}).status_code == 422
    # block ends the match and messaging; blocked user disappears from discovery
    assert client.post(f"/api/users/{b['id']}/block").status_code == 204
    assert client.post(f"/api/matches/{mid}/messages", json={"body": "still there?"}).status_code == 404
    assert all(c["user"]["id"] != a["id"] for c in b_client.get("/api/discover").json()["cards"])
    assert client.get(f"/api/users/{b['username']}").status_code == 404
    assert client.get("/api/me/blocks").json()[0]["id"] == b["id"]
    assert client.post("/api/reports", json={"user_id": b["id"], "reason": "spam", "details": "test"}).status_code == 201


def test_websocket_rejects_foreign_origin_and_anonymous(client, app_ready):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    make_user(client, discover=False)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()
    anon = TestClient(app_ready, base_url="http://testserver")
    with pytest.raises(WebSocketDisconnect):
        with anon.websocket_connect("/ws") as ws:
            ws.receive_json()


def test_demo_profiles_auto_like_when_compatible(client, app_ready):
    from cinemate.db import SessionLocal
    from cinemate.models import User, UserMovie
    import datetime as dt
    with SessionLocal() as db:
        d = User(email="demo-x@demo.cinemate.invalid", username="demo_scifi", display_name="Demo", password_hash="!x",
                 birth_date=dt.date(1990, 1, 1), discover_enabled=True, is_demo=True, fav_genres=[], languages=[], countries=[])
        db.add(d)
        db.flush()
        for i in range(4, 60, 10):
            db.add(UserMovie(user_id=d.id, movie_id=FIRST + i, rating=5.0, watched=True))
        db.commit()
        demo_id = d.id
    make_user(client, name="carol_demo")
    _rate(client, [FIRST + i for i in range(4, 60, 10)])
    r = client.post("/api/discover/swipe", json={"user_id": demo_id, "liked": True}).json()
    assert r["matched"] is True and r["user"]["is_demo"] is True


# ---------------- privacy & account deletion
def test_private_profile_and_hidden_history(client, app_ready):
    u = make_user(client, name="private_pat", discover=False)
    _rate(client, [FIRST + 1])
    client.patch("/api/me/privacy", json={"profile_private": True})
    other = TestClient(app_ready, base_url="http://testserver")
    other.headers.update({"X-Requested-With": "cinemate"})
    make_user(other, discover=False)
    p = other.get(f"/api/users/{u['username']}").json()
    assert p["private"] and "stats" not in p and "favorites" not in p
    assert other.get(f"/api/users/{u['username']}/diary").status_code == 403
    client.patch("/api/me/privacy", json={"profile_private": False, "hide_history": True})
    p = other.get(f"/api/users/{u['username']}").json()
    assert p["history_hidden"] and "recent" not in p
    assert other.get(f"/api/users/{u['username']}/diary").status_code == 403


def test_export_and_delete_account(client):
    u = make_user(client, name="delete_me", discover=False)
    _rate(client, [FIRST + 3])
    exp = client.get("/api/me/export").json()
    assert exp["profile"]["username"] == "delete_me" and len(exp["diary"]) == 1
    assert client.request("DELETE", "/api/me", json={"password": "wrong-pass1"}).status_code == 403
    assert client.request("DELETE", "/api/me", json={"password": "secret123A"}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"login": u["username"], "password": "secret123A"}).status_code == 401
    from cinemate.db import SessionLocal
    from cinemate.models import UserMovie
    from sqlalchemy import select
    with SessionLocal() as db:
        assert db.scalars(select(UserMovie).where(UserMovie.user_id == u["id"])).all() == []


def test_logout_all_revokes_tokens(client, app_ready):
    u = make_user(client, discover=False)
    second = login_as(app_ready, u["username"])
    assert second.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout-all")
    assert second.get("/api/auth/me").status_code == 401
