"""One-command, re-runnable ETL + training pipeline.

    python -m cinemate.pipeline            # everything (downloads are cached / resumable)
    python -m cinemate.pipeline --skip-eval
    python -m cinemate.pipeline --refresh  # re-query Wikidata/Wikipedia for films with missing metadata

Each step is idempotent: re-running only does missing work, and `load_db` upserts the catalogue
without touching user data.
"""
from __future__ import annotations

import argparse
import json
import time

from .config import RAW_DIR


def refresh_missing() -> None:
    """Drop cached enrichment records that came back empty so the next run re-queries them
    (Wikidata/Wikipedia are continuously edited; this is the update mechanism for metadata)."""
    for name, empty in (("wikidata.jsonl", lambda r: not r.get("wikidata") or not r.get("directors")),
                        ("wikipedia.jsonl", lambda r: not r.get("extract"))):
        p = RAW_DIR / name
        if not p.exists():
            continue
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        keep = [r for r in rows if not empty(r)]
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
        print(f"[refresh] {name}: {len(rows) - len(keep)} records queued for refetch")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-eval", action="store_true")
    ap.add_argument("--skip-enrich", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    t = time.time()
    from .etl import build, enrich, load_db, movielens
    from .ml import embed, train

    movielens.fetch()
    if a.refresh:
        refresh_missing()
    if not a.skip_enrich:
        enrich.run()
    build.build()
    if not a.skip_eval:
        from .ml import evaluate
        evaluate.run()
    train.train_core()
    embed.build()
    load_db.load()
    print(f"[pipeline] done in {time.time() - t:.0f}s")


if __name__ == "__main__":
    main()
