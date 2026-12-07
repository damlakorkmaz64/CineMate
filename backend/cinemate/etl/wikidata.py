"""Step 2: enrich movies via Wikidata (CC0, keyless SPARQL endpoint), joined on IMDb id.

Provides: original title, runtime, original language, countries, directors, cast and the
English Wikipedia article title (used for plot summaries + poster thumbnails).
Queries are batched and rate-limited, per the Wikidata Query Service user-agent policy.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .http import get

ENDPOINT = "https://query.wikidata.org/sparql"

Q_BASIC = """
SELECT ?imdb ?item ?origTitle ?dur ?langLabel ?article WHERE {
  VALUES ?imdb { %s }
  ?item wdt:P345 ?imdb .
  OPTIONAL { ?item wdt:P1476 ?origTitle . }
  OPTIONAL { ?item wdt:P2047 ?dur . }
  OPTIONAL { ?item wdt:P364 ?lang . ?lang rdfs:label ?langLabel . FILTER(LANG(?langLabel) IN ("en","mul")) }
  OPTIONAL { ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> . }
}"""

Q_COUNTRY = """
SELECT ?imdb ?label WHERE {
  VALUES ?imdb { %s }
  ?item wdt:P345 ?imdb ; wdt:P495 ?c . ?c rdfs:label ?label . FILTER(LANG(?label) IN ("en","mul"))
}"""

Q_DIRECTOR = """
SELECT ?imdb ?label WHERE {
  VALUES ?imdb { %s }
  ?item wdt:P345 ?imdb ; wdt:P57 ?p . ?p rdfs:label ?label . FILTER(LANG(?label) IN ("en","mul"))
}"""

# Wikidata stores cast unordered; rank actors by their own sitelink count as a "billing" proxy.
Q_CAST = """
SELECT ?imdb ?label ?links WHERE {
  VALUES ?imdb { %s }
  ?item wdt:P345 ?imdb . { ?item wdt:P161 ?p } UNION { ?item wdt:P725 ?p } . ?p rdfs:label ?label ; wikibase:sitelinks ?links .
  FILTER(LANG(?label) IN ("en","mul"))
}"""


def _run(query: str, attempts: int = 3) -> list[dict]:
    for a in range(attempts):
        try:
            r = get(ENDPOINT, params={"query": query, "format": "json"}, timeout=90,
                    headers={"Accept": "application/sparql-results+json"})
            return r.json()["results"]["bindings"]
        except ValueError:  # truncated JSON when the endpoint times out mid-stream
            if a == attempts - 1:
                raise
            time.sleep(5 * (a + 1))
    return []


def _safe_batch(chunk: list[str]) -> list[dict]:
    """Fetch a batch; on persistent failure split it so one heavy film can't stall the run."""
    try:
        return _fetch_batch(chunk)
    except Exception as e:  # noqa: BLE001
        if len(chunk) <= 5:
            print(f"[wikidata] giving up on {chunk}: {e}", flush=True)
            return []
        mid = len(chunk) // 2
        return _safe_batch(chunk[:mid]) + _safe_batch(chunk[mid:])


def _v(b: dict, k: str):
    return b[k]["value"] if k in b else None


def _fetch_batch(chunk: list[str]) -> list[dict]:
    values = " ".join(f'"{i}"' for i in chunk)
    recs = {i: {"imdb": i, "wikidata": None, "original_title": None, "runtime": None,
                "language": None, "countries": [], "directors": [], "cast": [], "article": None}
            for i in chunk}
    for b in _run(Q_BASIC % values):
        r = recs[_v(b, "imdb")]
        r["wikidata"] = r["wikidata"] or _v(b, "item").rsplit("/", 1)[-1]
        r["original_title"] = r["original_title"] or _v(b, "origTitle")
        if _v(b, "dur") and not r["runtime"]:
            try:
                d = float(_v(b, "dur"))
                r["runtime"] = int(d) if 30 <= d <= 600 else None
            except ValueError:
                pass
        r["language"] = r["language"] or _v(b, "langLabel")
        r["article"] = r["article"] or _v(b, "article")
    for key, q in (("countries", Q_COUNTRY), ("directors", Q_DIRECTOR)):
        for b in _run(q % values):
            lst = recs[_v(b, "imdb")][key]
            if _v(b, "label") not in lst:
                lst.append(_v(b, "label"))
    cast: dict[str, dict[str, int]] = {}
    for b in _run(Q_CAST % values):
        cast.setdefault(_v(b, "imdb"), {})[_v(b, "label")] = int(_v(b, "links"))
    for i, people in cast.items():
        recs[i]["cast"] = [p for p, _ in sorted(people.items(), key=lambda x: -x[1])[:8]]
    time.sleep(0.5)
    return list(recs.values())


def enrich(imdb_ids: list[str], cache: Path, batch: int = 100, workers: int = 3) -> dict[str, dict]:
    """imdb_ids like 'tt0114709'. Results cached as JSON lines so the step is resumable.
    Uses <=3 parallel queries (WDQS policy allows up to 5 per client)."""
    out: dict[str, dict] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            out[rec["imdb"]] = rec
    todo = [i for i in imdb_ids if i not in out]
    print(f"[wikidata] {len(out)} cached, {len(todo)} to fetch", flush=True)
    chunks = [todo[s:s + batch] for s in range(0, len(todo), batch)]
    done = 0
    with open(cache, "a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as pool:
        for recs in pool.map(_safe_batch, chunks):
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                out[r["imdb"]] = r
            f.flush()
            done += len(recs)
            print(f"[wikidata] {done}/{len(todo)}", flush=True)
    return out
