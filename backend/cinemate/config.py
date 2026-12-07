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

# CINEMATE_ENV=production switches on safe defaults and refuses to start with an insecure configuration
PRODUCTION = os.getenv("CINEMATE_ENV", "development").lower() == "production"

DATABASE_URL = os.getenv("CINEMATE_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'cinemate.db').as_posix()}")


def _secret_key() -> str:
    """Use env secret; otherwise persist a random key locally (never a hard-coded default)."""
    env = os.getenv("CINEMATE_SECRET_KEY")
    if env:
        if PRODUCTION and len(env) < 32:
            raise RuntimeError("CINEMATE_SECRET_KEY must be at least 32 characters in production")
        return env
    if PRODUCTION:
        # the container disk is ephemeral: a generated key would change on every restart and log everyone out
        raise RuntimeError("CINEMATE_SECRET_KEY is required in production")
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
# Production serves the SPA from the same origin, so no cross-origin access is needed by default
CORS_ORIGINS = [o for o in os.getenv("CINEMATE_CORS_ORIGINS", "" if PRODUCTION else "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]
COOKIE_SECURE = os.getenv("CINEMATE_COOKIE_SECURE", "1" if PRODUCTION else "0") == "1"
# Posters are hotlinked from Wikimedia. ~95% are English-Wikipedia files used there under a *non-free*
# fair-use rationale that does not cover other websites; ~5% are on Wikimedia Commons (public domain or
# Creative Commons, reusable with attribution). CINEMATE_POSTERS:
#   all      every poster (local / personal use only)
#   commons  only freely licensed Commons posters, credited in the UI (default in production)
#   none     no posters
# The legacy switch CINEMATE_SHOW_POSTERS=0 still means "none". See DATA_SOURCES.md.
_legacy_off = os.getenv("CINEMATE_SHOW_POSTERS", "1") == "0"
POSTER_MODE = os.getenv("CINEMATE_POSTERS", "none" if _legacy_off else ("commons" if PRODUCTION else "all")).lower()
if POSTER_MODE not in ("all", "commons", "none"):
    raise RuntimeError("CINEMATE_POSTERS must be one of: all, commons, none")
SHOW_POSTERS = POSTER_MODE != "none"


def is_commons(url: str | None) -> bool:
    return isinstance(url, str) and "/wikipedia/commons/" in url


def poster(url: str | None) -> str | None:
    # catalogue rows come from pandas, where a missing poster is NaN (a float), not None
    if not isinstance(url, str) or not url or POSTER_MODE == "none":
        return None
    if POSTER_MODE == "commons" and not is_commons(url):
        return None
    return url


# Behind a reverse proxy (Render's load balancer, Cloudflare, a local tunnel) every request arrives from the
# proxy's address, so per-IP rate limits would be shared by all visitors. With TRUST_PROXY=1 the client IP is
# read from CF-Connecting-IP / True-Client-IP (set by Cloudflare, which overwrites client-supplied values) or
# else from X-Forwarded-For, counting PROXY_HOPS entries from the right (entries further left are
# client-controlled). Headers are only honoured when the direct peer is a private/loopback address, so an
# internet client talking to the app directly cannot spoof them.
TRUST_PROXY = os.getenv("CINEMATE_TRUST_PROXY", "1" if PRODUCTION else "0") == "1"
PROXY_HOPS = max(1, int(os.getenv("CINEMATE_PROXY_HOPS", "1")))
# Platforms whose edge OVERWRITES a client-IP header on every request (Vercel: x-real-ip) can name it here;
# it is then trusted whatever the direct peer is (serverless functions may not see a peer address at all).
CLIENT_IP_HEADER = os.getenv("CINEMATE_CLIENT_IP_HEADER", "").strip().lower()

MIN_MATCH_AGE = 18
# No-signup demo ("Kayıt olmadan dene"): guest accounts live this long, then are deleted with all their data
GUEST_TTL_HOURS = int(os.getenv("CINEMATE_GUEST_TTL_HOURS", "24"))
GUEST_MAX_ACTIVE = int(os.getenv("CINEMATE_GUEST_MAX_ACTIVE", "300"))  # protects free-tier DB storage
GUEST_ENABLED = os.getenv("CINEMATE_GUEST_ENABLED", "1") == "1"
# Multiplies every per-IP rate limit. Keep 1 in real use; the isolated browser-E2E server raises it
# because the whole suite registers many accounts from one IP (127.0.0.1) within minutes.
RATE_LIMIT_MULTIPLIER = max(1, int(os.getenv("CINEMATE_RATE_LIMIT_MULTIPLIER", "1")))
# Demo community accounts (seeded from real, anonymised MovieLens rating histories) reciprocate likes
DEMO_AUTO_LIKE = os.getenv("CINEMATE_DEMO_AUTO_LIKE", "1") == "1"
EMBED_MODEL = os.getenv("CINEMATE_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")  # optional, free; app works without it
USER_AGENT = "CineMate-ETL/0.1 (local open-source research project)"
