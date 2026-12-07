"""Attribution for freely licensed (Wikimedia Commons) posters; see etl/commons.py and DATA_SOURCES.md."""
from __future__ import annotations

import json
from functools import lru_cache

from .config import PROCESSED_DIR, is_commons, poster


@lru_cache(maxsize=1)
def _licences() -> dict[str, dict]:
    p = PROCESSED_DIR / "poster_licences.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def poster_credit(url: str | None) -> dict | None:
    """Credit line for a displayed Commons poster: author, licence and the file page (None otherwise)."""
    if not poster(url) or not is_commons(url):
        return None
    info = _licences().get(url)
    if info is None:
        return {"source": "Wikimedia Commons", "license": None, "artist": None, "page": None, "license_url": None}
    artist = info.get("artist") or ""
    if artist.lower().startswith("unknown"):
        artist = ""
    return {"source": "Wikimedia Commons", "license": info.get("license"), "license_url": info.get("license_url"),
            "artist": artist or None, "page": info.get("page")}
