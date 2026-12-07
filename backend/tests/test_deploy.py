"""Production concerns: client IP behind a proxy, database URL handling, Postgres-portable queries."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from conftest import make_user

FIRST = 1000


def _req(peer, headers):
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers={k.lower(): v for k, v in headers.items()})


@pytest.fixture()
def proxy(monkeypatch):
    import cinemate.security as s
    monkeypatch.setattr(s, "TRUST_PROXY", True)
    monkeypatch.setattr(s, "PROXY_HOPS", 1)
    return s


def test_client_ip_ignores_forwarding_headers_by_default():
    from cinemate.security import client_ip
    assert client_ip(_req("10.0.0.5", {"CF-Connecting-IP": "1.2.3.4", "X-Forwarded-For": "5.6.7.8"})) == "10.0.0.5"


def test_client_ip_behind_trusted_proxy(proxy):
    assert proxy.client_ip(_req("10.0.0.5", {"CF-Connecting-IP": "1.2.3.4"})) == "1.2.3.4"
    assert proxy.client_ip(_req("127.0.0.1", {"True-Client-IP": "2001:db8::1"})) == "2001:db8::1"
    # XFF: the left part is client-controlled; take the entry appended by our proxy (rightmost)
    assert proxy.client_ip(_req("10.0.0.5", {"X-Forwarded-For": "9.9.9.9, 1.2.3.4"})) == "1.2.3.4"
    proxy.PROXY_HOPS = 2
    assert proxy.client_ip(_req("10.0.0.5", {"X-Forwarded-For": "9.9.9.9, 1.2.3.4, 172.16.0.1"})) == "1.2.3.4"


def test_platform_client_ip_header(proxy, monkeypatch):
    monkeypatch.setattr(proxy, "CLIENT_IP_HEADER", "x-real-ip")
    assert proxy.client_ip(_req("unknown", {"X-Real-IP": "203.0.113.9"})) == "203.0.113.9"
    assert proxy.client_ip(_req("unknown", {"X-Real-IP": "junk"})) == "unknown"


def test_client_ip_rejects_spoofing_and_garbage(proxy):
    # a public peer talking to us directly cannot choose its rate-limit bucket
    assert proxy.client_ip(_req("8.8.8.8", {"CF-Connecting-IP": "1.2.3.4"})) == "8.8.8.8"
    assert proxy.client_ip(_req("10.0.0.5", {"CF-Connecting-IP": "not-an-ip", "X-Forwarded-For": "<script>"})) == "10.0.0.5"


def test_database_url_normalisation():
    from cinemate.db import normalise_url
    assert normalise_url("postgres://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert normalise_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalise_url("sqlite:///x.db") == "sqlite:///x.db"


def test_genre_filter_and_year_sorts(client):
    r = client.get("/api/movies/search", params={"genre": "Horror", "size": 60}).json()
    assert r["items"] and all("Horror" in m["genres"] for m in r["items"])
    years = [m["year"] for m in client.get("/api/movies/search", params={"sort": "newest", "size": 60}).json()["items"]]
    known = [y for y in years if y is not None]
    assert known == sorted(known, reverse=True) and (None not in years or years.index(None) >= len(known))


def test_diary_rating_sort_puts_unrated_last(client):
    make_user(client, discover=False)
    client.put(f"/api/me/movies/{FIRST + 1}", json={"watched": True})
    client.put(f"/api/me/movies/{FIRST + 2}", json={"rating": 4})
    client.put(f"/api/me/movies/{FIRST + 3}", json={"rating": 2})
    items = client.get("/api/me/movies", params={"kind": "watched", "sort": "rating"}).json()["items"]
    ratings = [i["entry"]["rating"] for i in items]
    assert ratings[:2] == [4, 2] and ratings[-1] is None


# ---------------- posters: only freely licensed files on a public deployment
COMMONS = "https://upload.wikimedia.org/wikipedia/commons/a/ab/Poster.jpg"
ENWIKI = "https://upload.wikimedia.org/wikipedia/en/a/ab/Poster.jpg"


def test_poster_modes(monkeypatch):
    import cinemate.config as c
    monkeypatch.setattr(c, "POSTER_MODE", "all")
    assert c.poster(ENWIKI) == ENWIKI and c.poster(COMMONS) == COMMONS
    monkeypatch.setattr(c, "POSTER_MODE", "commons")
    assert c.poster(ENWIKI) is None and c.poster(COMMONS) == COMMONS
    assert c.poster(float("nan")) is None and c.poster(None) is None  # pandas NaN for films without a poster
    monkeypatch.setattr(c, "POSTER_MODE", "all")
    assert c.poster(float("nan")) is None
    monkeypatch.setattr(c, "POSTER_MODE", "none")
    assert c.poster(COMMONS) is None and c.poster(None) is None


def test_commons_file_name_from_urls():
    from cinemate.etl.commons import commons_file
    assert commons_file("https://thumb.wikimedia.org/wikipedia/commons/thumb/d/db/A_b%281%29.jpg/500px-A_b%281%29.jpg") == "A_b(1).jpg"
    assert commons_file(COMMONS) == "Poster.jpg"
    assert commons_file(ENWIKI) is None


def test_production_refuses_insecure_secret(tmp_path):
    import os
    import subprocess
    import sys
    env = {**os.environ, "CINEMATE_ENV": "production", "CINEMATE_DATA_DIR": str(tmp_path)}
    env.pop("CINEMATE_SECRET_KEY", None)
    run = lambda e: subprocess.run([sys.executable, "-c", "import cinemate.config as c; print(c.COOKIE_SECURE, c.TRUST_PROXY, c.POSTER_MODE, c.CORS_ORIGINS)"],
                                   env=e, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert run(env).returncode != 0  # no secret
    assert run({**env, "CINEMATE_SECRET_KEY": "short"}).returncode != 0
    ok = run({**env, "CINEMATE_SECRET_KEY": "x" * 48})
    assert ok.returncode == 0 and ok.stdout.split() == ["True", "True", "commons", "[]"], ok.stdout + ok.stderr


# ---------------- bootstrap: verified download of the private artefact archive
def _archive(tmp_path, files: dict[str, bytes], evil: str | None = None):
    import hashlib
    import io
    import json
    import tarfile
    arc = tmp_path / "a.tar.gz"
    manifest = {"files": {k: {"sha256": hashlib.sha256(v).hexdigest(), "bytes": len(v)} for k, v in files.items()}}
    with tarfile.open(arc, "w:gz") as t:
        for name, data in list(files.items()) + [("MANIFEST.json", json.dumps(manifest).encode())] + ([(evil, b"x")] if evil else []):
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    return arc, hashlib.sha256(arc.read_bytes()).hexdigest()


@pytest.fixture()
def served(tmp_path):
    import functools
    import http.server
    import threading
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path)))
    srv.RequestHandlerClass.log_message = lambda *a: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _bootstrap(monkeypatch, data):
    import cinemate.deploy.bootstrap as b
    monkeypatch.setattr(b, "DATA_DIR", data)
    monkeypatch.setattr(b, "MARKER", data / ".artefacts.sha256")
    monkeypatch.setattr(b, "REQUIRED", [data / "processed" / "movies.parquet"])
    return b


def test_bootstrap_downloads_verifies_and_extracts(tmp_path, served, monkeypatch):
    arc, digest = _archive(tmp_path, {"processed/movies.parquet": b"PAR1", "models/x.npy": b"123"})
    data = tmp_path / "data"
    b = _bootstrap(monkeypatch, data)
    monkeypatch.setenv("CINEMATE_ARTEFACTS_URL", f"{served}/{arc.name}")
    monkeypatch.setenv("CINEMATE_ARTEFACTS_SHA256", digest)
    b.fetch_artefacts()
    assert (data / "processed" / "movies.parquet").read_bytes() == b"PAR1"
    assert (data / ".artefacts.sha256").read_text() == digest
    b.fetch_artefacts()  # second start: no download needed (server could even be gone)


def test_bootstrap_rejects_wrong_checksum_and_path_traversal(tmp_path, served, monkeypatch):
    import tarfile
    arc, digest = _archive(tmp_path, {"processed/movies.parquet": b"PAR1"})
    b = _bootstrap(monkeypatch, tmp_path / "d1")
    monkeypatch.setenv("CINEMATE_ARTEFACTS_URL", f"{served}/{arc.name}")
    monkeypatch.setenv("CINEMATE_ARTEFACTS_SHA256", "0" * 64)
    with pytest.raises(SystemExit):
        b.fetch_artefacts()
    assert not (tmp_path / "d1" / "processed").exists()
    (tmp_path / "e").mkdir()
    evil, digest2 = _archive(tmp_path / "e", {"processed/movies.parquet": b"PAR1"}, evil="../escaped.txt")
    b = _bootstrap(monkeypatch, tmp_path / "d2")
    monkeypatch.setenv("CINEMATE_ARTEFACTS_URL", f"{served}/e/{evil.name}")
    monkeypatch.setenv("CINEMATE_ARTEFACTS_SHA256", digest2)
    with pytest.raises((tarfile.TarError, SystemExit)):
        b.fetch_artefacts()
    assert not (tmp_path / "escaped.txt").exists()


def test_bootstrap_requires_url_and_checksum(tmp_path, monkeypatch):
    b = _bootstrap(monkeypatch, tmp_path / "d")
    monkeypatch.delenv("CINEMATE_ARTEFACTS_URL", raising=False)
    with pytest.raises(SystemExit):
        b.fetch_artefacts()
    monkeypatch.setenv("CINEMATE_ARTEFACTS_URL", "http://127.0.0.1:9/x")
    monkeypatch.delenv("CINEMATE_ARTEFACTS_SHA256", raising=False)
    with pytest.raises(SystemExit):
        b.fetch_artefacts()


def test_github_file_url_becomes_api_url():
    from cinemate.deploy.bootstrap import github_api_url
    assert github_api_url("https://github.com/me/cinemate-data/blob/main/cinemate-artefacts.tar.gz") == \
        "https://api.github.com/repos/me/cinemate-data/contents/cinemate-artefacts.tar.gz?ref=main"
    assert github_api_url("https://example.org/a.tar.gz") == "https://example.org/a.tar.gz"


def test_ensure_ready_runs_once_and_retries_after_failure(monkeypatch):
    import threading

    import cinemate.deploy.bootstrap as b
    import cinemate.main as m
    calls = []
    fail = {"on": True}

    def step(name):
        def run():
            calls.append(name)
            if name == "fetch" and fail["on"]:
                raise RuntimeError("network down")
        return run
    monkeypatch.setattr(b, "_ready", threading.Event())
    monkeypatch.setattr(b, "fetch_artefacts", step("fetch"))
    monkeypatch.setattr(b, "ensure_encoder", step("encoder"))
    monkeypatch.setattr(b, "prepare_database", step("db"))
    monkeypatch.setattr(m, "_cleanup_guests", step("cleanup"))
    with pytest.raises(RuntimeError):
        b.ensure_ready()
    assert not b._ready.is_set()            # a failed cold start is retried by the next request
    fail["on"] = False
    b.ensure_ready()
    b.ensure_ready()
    assert calls == ["fetch", "fetch", "encoder", "db", "cleanup"]


def test_lazy_bootstrap_failure_returns_503_only_for_api(client, monkeypatch):
    import cinemate.deploy.bootstrap as b
    import cinemate.main as m

    def broken():
        raise RuntimeError("missing CINEMATE_ARTEFACTS_URL")
    monkeypatch.setattr(m, "LAZY_BOOTSTRAP", True)
    monkeypatch.setattr(b, "ensure_ready", broken)
    r = client.get("/api/health")
    assert r.status_code == 503 and "Sunucu" in r.json()["detail"]
    monkeypatch.setattr(b, "ensure_ready", lambda: None)
    assert client.get("/api/health").status_code == 200


def test_vercel_requirements_match_production_pins():
    """The flat root requirements.txt (Vercel) must pin exactly what the Docker image uses, plus onnx."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]

    def pins(p):
        lines = (ln.split("#")[0].strip() for ln in p.read_text(encoding="utf-8").splitlines())
        return {ln for ln in lines if ln}
    vercel, prod = pins(root / "requirements.txt"), pins(root / "backend" / "requirements-prod.txt")
    assert not any(ln.startswith("-") for ln in vercel)   # no -r / -e / options: Vercel cannot parse them
    assert vercel == prod | {"onnx==1.23.2"}
