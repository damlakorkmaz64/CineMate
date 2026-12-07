"""Prepare a deployment: data, query encoder and database. Every step is idempotent.

  1. fetch the private artefact archive (CINEMATE_ARTEFACTS_URL [+ _TOKEN]) unless already present,
     verify its SHA-256 (CINEMATE_ARTEFACTS_SHA256) and extract it safely;
  2. build the low-memory query encoder from the public Apache-2.0 model if it is missing
     (pinned revision, output checksums verified; see ml/slim_encoder.py);
  3. create / migrate tables, load the film catalogue into the database if it is missing or outdated, and
     seed the demo community (badged "Demo", from anonymous MovieLens histories) if there is none. A
     PostgreSQL advisory lock makes this safe when several serverless instances cold-start at once.

Two ways to run it:
  * container (Docker / Render):  ``python -m cinemate.deploy.bootstrap`` prepares everything, then execs uvicorn;
  * serverless (Vercel):  CINEMATE_LAZY_BOOTSTRAP=1 makes the app call ``ensure_ready()`` on its first request
    (data goes to CINEMATE_DATA_DIR, e.g. /tmp/cinemate, because the function filesystem is read-only).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

from ..config import DATA_DIR, MODEL_DIR, PROCESSED_DIR

MARKER = DATA_DIR / ".artefacts.sha256"
REQUIRED = [PROCESSED_DIR / "movies.parquet", MODEL_DIR / "item_factors.npy"]


def log(msg: str) -> None:
    print(f"[bootstrap] {msg}", flush=True)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def github_api_url(url: str) -> str:
    """Accept the human-friendly GitHub file URL of a private repository and turn it into the API URL that
    works with a token:  https://github.com/OWNER/REPO/blob/BRANCH/PATH  ->  api.github.com/.../contents/PATH?ref=BRANCH"""
    m = re.match(r"^https://github\.com/([^/]+)/([^/]+)/(?:blob|raw)/([^/]+)/(.+)$", url)
    if m:
        owner, repo, ref, path = m.groups()
        return f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    return url


def fetch_artefacts() -> None:
    url = os.getenv("CINEMATE_ARTEFACTS_URL", "").strip()
    want = os.getenv("CINEMATE_ARTEFACTS_SHA256", "").strip().lower()
    if all(p.exists() for p in REQUIRED) and (not want or (MARKER.exists() and MARKER.read_text().strip() == want)):
        log("artefacts present")
        return
    if not url:
        raise SystemExit("CINEMATE_ARTEFACTS_URL is not set and artefacts are missing (see DEPLOYMENT.md)")
    if not want:
        raise SystemExit("CINEMATE_ARTEFACTS_SHA256 is required to verify the downloaded archive")
    import requests  # certifi CA bundle; TLS verification stays on
    headers = {"User-Agent": "CineMate-deploy"}
    token = os.getenv("CINEMATE_ARTEFACTS_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = github_api_url(url)
    if "api.github.com" in url:
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        # file in a (private) repository -> raw bytes (up to 100 MB); release asset -> binary
        headers["Accept"] = "application/vnd.github.raw+json" if "/contents/" in url else "application/octet-stream"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=DATA_DIR, suffix=".tar.gz", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        log("downloading artefacts")
        with requests.get(url, headers=headers, stream=True, timeout=(15, 300)) as r:
            if r.status_code in (401, 403, 404):
                raise SystemExit(f"artefact download refused ({r.status_code}): check CINEMATE_ARTEFACTS_URL / _TOKEN")
            r.raise_for_status()
            with tmp_path.open("wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        got = _sha256(tmp_path)
        if got != want:
            raise SystemExit(f"artefact checksum mismatch: got {got}")
        with tarfile.open(tmp_path, "r:gz") as tar:
            tar.extractall(DATA_DIR, filter="data")  # rejects absolute paths, '..', links outside, devices
        manifest = json.loads((DATA_DIR / "MANIFEST.json").read_text())
        for arc, meta in manifest["files"].items():
            if _sha256(DATA_DIR / arc) != meta["sha256"]:
                raise SystemExit(f"file checksum mismatch after extract: {arc}")
        MARKER.write_text(want)
        log(f"artefacts ready ({len(manifest['files'])} files verified)")
    finally:
        tmp_path.unlink(missing_ok=True)


def ensure_encoder() -> None:
    from ..ml.slim_encoder import EXPECTED_SHA256, build
    out = MODEL_DIR / "query_encoder"
    if all((out / f).exists() for f in EXPECTED_SHA256):
        return
    log("building query encoder from the public model")
    build(out)


def _db_lock():
    """Serialise catalogue loading across processes (PostgreSQL advisory lock; no-op on SQLite)."""
    from contextlib import contextmanager

    from sqlalchemy import text

    from ..db import engine

    @contextmanager
    def lock():
        if engine.dialect.name != "postgresql":
            yield
            return
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(727274)"))
            try:
                yield
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(727274)"))
                conn.commit()
    return lock()


def prepare_database() -> None:
    with _db_lock():
        _prepare_database()


def _prepare_database() -> None:
    import pandas as pd
    from sqlalchemy import func, select

    from ..db import SessionLocal
    from ..main import init_db
    from ..models import Movie, User

    init_db()
    n_expected = len(pd.read_parquet(PROCESSED_DIR / "movies.parquet", columns=["movie_id"]))
    with SessionLocal() as db:
        n_movies = db.scalar(select(func.count()).select_from(Movie).where(Movie.idx >= 0)) or 0
        n_demo = db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True))) or 0
    if n_movies != n_expected or os.getenv("CINEMATE_RELOAD_CATALOGUE") == "1":
        log(f"loading catalogue into the database ({n_movies} -> {n_expected} films)")
        from ..etl.load_db import load
        load()
    else:
        log(f"catalogue up to date ({n_movies} films)")
    if n_demo == 0 and os.getenv("CINEMATE_SEED_DEMO", "1") == "1":
        log("seeding demo community")
        from ..seed_demo import seed
        seed()
    else:
        log(f"demo profiles: {n_demo}")


_ready = threading.Event()
_ready_lock = threading.Lock()


def ensure_ready() -> None:
    """Run all preparation once per process (thread-safe); later calls return immediately."""
    if _ready.is_set():
        return
    with _ready_lock:
        if _ready.is_set():
            return
        fetch_artefacts()
        ensure_encoder()
        prepare_database()
        from ..main import _cleanup_guests
        _cleanup_guests()
        _ready.set()


def main() -> None:
    fetch_artefacts()
    ensure_encoder()
    prepare_database()
    port = os.getenv("PORT", "8000")
    args = [sys.executable, "-m", "uvicorn", "cinemate.main:app", "--host", "0.0.0.0", "--port", port, "--workers", "1",
            # client IPs come from our own trusted-proxy logic (security.client_ip), not uvicorn's
            "--no-proxy-headers", "--no-server-header", "--timeout-keep-alive", "30"]
    log(f"starting server on :{port}")
    sys.stdout.flush()
    os.execv(sys.executable, args)


if __name__ == "__main__":
    main()
