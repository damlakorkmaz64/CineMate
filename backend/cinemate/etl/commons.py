"""Licence + author metadata for posters hosted on Wikimedia Commons (keyless MediaWiki API).

Why: about 95% of the posters we link come from English Wikipedia, where they are *non-free* files used
under Wikipedia's own fair-use rationale; that rationale does not extend to other websites. Files on
Wikimedia Commons are freely licensed or public domain and may be reused **with attribution**. A public
deployment therefore shows only Commons posters (``CINEMATE_POSTERS=commons``) and credits each one.

Output: ``processed/poster_licences.json``  {poster_url: {file, license, license_url, artist, credit, page}}

    python -m cinemate.etl.commons
"""
from __future__ import annotations

import html
import json
import re
from urllib.parse import unquote

import pandas as pd

from ..config import PROCESSED_DIR
from .http import get

API = "https://commons.wikimedia.org/w/api.php"
_TAG = re.compile(r"<[^>]+>")


def commons_file(url: str | None) -> str | None:
    """File name of a Commons-hosted image URL (direct or thumbnail), else None."""
    if not url or "/wikipedia/commons/" not in url:
        return None
    parts = url.split("/wikipedia/commons/", 1)[1].split("/")
    name = parts[3] if parts[0] == "thumb" else parts[2]
    return unquote(name)


def _text(v: str | None) -> str:
    return html.unescape(_TAG.sub("", v or "")).strip()


def fetch(names: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for s in range(0, len(names), 50):
        batch = names[s:s + 50]
        r = get(API, params={"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "extmetadata|url",
                             "titles": "|".join(f"File:{n}" for n in batch)}).json()
        norm = {x["to"]: x["from"] for x in r.get("query", {}).get("normalized", [])}
        for page in r.get("query", {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            md = info.get("extmetadata", {})
            title = norm.get(page.get("title", ""), page.get("title", ""))
            name = title.removeprefix("File:")
            out[name] = {
                "file": name,
                "license": _text(md.get("LicenseShortName", {}).get("value")),
                "license_url": md.get("LicenseUrl", {}).get("value") or None,
                "artist": _text(md.get("Artist", {}).get("value"))[:200],
                "credit": _text(md.get("Credit", {}).get("value"))[:200],
                "attribution_required": (md.get("AttributionRequired", {}).get("value") == "true"),
                "page": info.get("descriptionurl"),
            }
    return out


def run() -> dict:
    m = pd.read_parquet(PROCESSED_DIR / "movies.parquet", columns=["poster_url"])
    urls = [u for u in m.poster_url.dropna().unique() if commons_file(u)]
    by_name = fetch(sorted({commons_file(u) for u in urls}))
    res = {u: by_name[commons_file(u)] for u in urls if commons_file(u) in by_name and by_name[commons_file(u)]["license"]}
    (PROCESSED_DIR / "poster_licences.json").write_text(json.dumps(res, ensure_ascii=False, indent=0))
    print(f"[commons] licence metadata for {len(res)}/{len(urls)} Commons posters")
    return res


if __name__ == "__main__":
    run()
