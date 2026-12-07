"""Central configuration. All values can be overridden with environment variables."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("CINEMATE_DATA_DIR", ROOT_DIR / "data"))
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MODEL_DIR = DATA_DIR / "models"

DATABASE_URL = os.getenv("CINEMATE_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'cinemate.db').as_posix()}")


def _secret_key() -> str:
    """Use env secret; otherwise persist a random key locally (never a hard-coded default)."""
    env = os.getenv("CINEMATE_SECRET_KEY")
    if env:
        return env
    path = DATA_DIR / ".secret_key"
    if path.exists():
        return path.read_text().strip()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(48)
    path.write_text(key)
    return key


SECRET_KEY = _secret_key()
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.getenv("CINEMATE_TOKEN_MINUTES", str(60 * 24 * 7)))
CORS_ORIGINS = [o for o in os.getenv("CINEMATE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]
COOKIE_SECURE = os.getenv("CINEMATE_COOKIE_SECURE", "0") == "1"
# Posters are hotlinked from Wikimedia (most film posters on English Wikipedia are non-free "fair use"
# files). Fine for local/personal use; set CINEMATE_SHOW_POSTERS=0 for a public deployment unless you
# switch to a source whose terms allow it (e.g. TMDB with your own free key). See DATA_SOURCES.md.
SHOW_POSTERS = os.getenv("CINEMATE_SHOW_POSTERS", "1") == "1"


def poster(url: str | None) -> str | None:
    return url if SHOW_POSTERS else None


MIN_MATCH_AGE = 18
# Multiplies every per-IP rate limit. Keep 1 in real use; the isolated browser-E2E server raises it
# because the whole suite registers many accounts from one IP (127.0.0.1) within minutes.
RATE_LIMIT_MULTIPLIER = max(1, int(os.getenv("CINEMATE_RATE_LIMIT_MULTIPLIER", "1")))
# Demo community accounts (seeded from real, anonymised MovieLens rating histories) reciprocate likes
DEMO_AUTO_LIKE = os.getenv("CINEMATE_DEMO_AUTO_LIKE", "1") == "1"
EMBED_MODEL = os.getenv("CINEMATE_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")  # optional, free; app works without it
USER_AGENT = "CineMate-ETL/0.1 (local open-source research project)"
