"""Step 3: plot summaries + poster thumbnails from English Wikipedia (MediaWiki Action API, keyless).

Text is CC BY-SA 4.0 -> we store the source URL and show attribution in the UI.
Poster thumbnails are usually non-free (fair use) images hosted on upload.wikimedia.org; we only
hotlink the thumbnail URL for display and never re-host it (see DATA_SOURCES.md).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import unquote

from .http import get

API = "https://en.wikipedia.org/w/api.php"


def title_from_url(url: str) -> str:
    return unquote(url.rsplit("/wiki/", 1)[-1]).replace("_", " ")


def fetch(titles: list[str], cache: Path, batch: int = 20) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            out[rec["title"]] = rec
    todo = [t for t in dict.fromkeys(titles) if t not in out]
    print(f"[wikipedia] {len(out)} cached, {len(todo)} to fetch")
    with open(cache, "a", encoding="utf-8") as f:
        for s in range(0, len(todo), batch):
            chunk = todo[s:s + batch]
            params = {
                "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                "prop": "extracts|pageimages", "exintro": "1", "explaintext": "1", "exlimit": "max",
                "piprop": "thumbnail", "pithumbsize": "500", "pilicense": "any", "pilimit": "max",
                "titles": "|".join(chunk),
            }
            data = get(API, params=params).json().get("query", {})
            alias = {t: t for t in chunk}
            for key in ("normalized", "redirects"):
                for n in data.get(key, []):
                    for orig, cur in list(alias.items()):
                        if cur == n["from"]:
                            alias[orig] = n["to"]
            pages = {p["title"]: p for p in data.get("pages", [])}
            for t in chunk:
                p = pages.get(alias[t], {})
                rec = {"title": t, "extract": (p.get("extract") or "").strip() or None,
                       "poster": (p.get("thumbnail") or {}).get("source")}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out[t] = rec
            f.flush()
            if (s // batch) % 25 == 0:
                print(f"[wikipedia] {min(s + batch, len(todo))}/{len(todo)}")
            time.sleep(0.5)
    return out
