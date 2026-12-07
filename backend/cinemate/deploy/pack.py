"""Package the runtime artefacts a deployment needs into one archive (run locally after the pipeline).

The archive contains MovieLens-derived data (catalogue, tag genome, trained factors, 300 demo users'
ratings). MovieLens' licence forbids public redistribution, so the archive must be stored PRIVATELY
(e.g. a release asset of a private GitHub repository) and fetched by the server with a read-only token.
It is never committed to the public code repository. Contents (~70 MB compressed):

    processed/movies.parquet  genome.npy  genome_tags.json  poster_licences.json  demo_ratings.parquet
    models/content.npy  item_factors.npy  text_emb.npy  tag_emb.npy  eval_results.json  meta.json
    MANIFEST.json  (sha256 of every file + provenance)

The production query encoder is NOT included: it is rebuilt from the public Apache-2.0 model during the
Docker build (``ml.slim_encoder``).

    python -m cinemate.deploy.pack [--out dist/cinemate-artefacts.tar.gz]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import MODEL_DIR, PROCESSED_DIR, ROOT_DIR

FILES = {
    "processed": ["movies.parquet", "genome.npy", "genome_tags.json", "poster_licences.json"],
    "models": ["content.npy", "item_factors.npy", "text_emb.npy", "tag_emb.npy", "eval_results.json", "meta.json"],
}
DEMO_N, DEMO_SEED = 300, 7  # must match seed_demo.seed() defaults


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def demo_ratings() -> pd.DataFrame:
    """Exactly the users seed_demo.seed() picks (same RNG draw), so the server can seed without the 161 MB file."""
    r = pd.read_parquet(PROCESSED_DIR / "ratings_train.parquet")
    counts = r.userId.value_counts()
    pool = counts[(counts >= 40) & (counts <= 600)].index.to_numpy()
    chosen = np.random.default_rng(DEMO_SEED).choice(pool, DEMO_N, replace=False)
    return r[r.userId.isin(chosen)].reset_index(drop=True)


def build(out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        demo = Path(td) / "demo_ratings.parquet"
        demo_ratings().to_parquet(demo, index=False)
        entries: list[tuple[Path, str]] = [(demo, "processed/demo_ratings.parquet")]
        for folder, names in FILES.items():
            base = PROCESSED_DIR if folder == "processed" else MODEL_DIR
            for n in names:
                p = base / n
                if not p.exists():
                    raise SystemExit(f"[pack] missing {p} - run the pipeline (and `python -m cinemate.etl.commons`) first")
                entries.append((p, f"{folder}/{n}"))
        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "licence": "Contains data derived from MovieLens 25M (GroupLens Research). Non-commercial use only; "
                       "do NOT redistribute publicly. Wikidata CC0; Wikipedia text CC BY-SA 4.0; poster licences in poster_licences.json.",
            "files": {arc: {"sha256": sha256(p), "bytes": p.stat().st_size} for p, arc in entries},
        }
        mf = Path(td) / "MANIFEST.json"
        mf.write_text(json.dumps(manifest, indent=2))
        with tarfile.open(out, "w:gz", compresslevel=6) as tar:
            for p, arc in entries + [(mf, "MANIFEST.json")]:
                tar.add(p, arcname=arc)
    digest = sha256(out)
    print(f"[pack] wrote {out} ({out.stat().st_size / 2**20:.1f} MB)")
    print(f"[pack] CINEMATE_ARTEFACTS_SHA256={digest}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT_DIR / "deploy_bundle" / "cinemate-artefacts.tar.gz")
    build(ap.parse_args().out)
