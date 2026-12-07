"""Test fixtures.

Unit/API tests run against a small *synthetic fixture catalogue* (deterministic, fast, no downloads).
Tests marked `real` load the actual MovieLens-based artefacts from data/ and are skipped if absent.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REAL_DATA = Path(__file__).resolve().parents[2] / "data"
_TMP = Path(tempfile.mkdtemp(prefix="cinemate-test-"))
os.environ["CINEMATE_DATA_DIR"] = str(_TMP)
os.environ["CINEMATE_SECRET_KEY"] = "test-secret-key-not-for-production-0123456789"
os.environ["CINEMATE_DEMO_AUTO_LIKE"] = "1"
# Run the same suite on PostgreSQL (as in production) by pointing this at an EMPTY, disposable database:
#   CINEMATE_TEST_DATABASE_URL=postgresql://... pytest -q      (all its tables are dropped first)
if os.getenv("CINEMATE_TEST_DATABASE_URL"):
    os.environ["CINEMATE_DATABASE_URL"] = os.environ["CINEMATE_TEST_DATABASE_URL"]

TAGS = ["twist ending", "psychological", "funny", "feel-good", "dark", "atmospheric", "space", "time travel", "strong female lead",
        "romantic", "violent", "depressing", "heist", "family", "visually appealing", "slow"]
GENRE_SETS = [["Comedy"], ["Comedy", "Romance"], ["Horror"], ["Horror", "Thriller"], ["Sci-Fi"], ["Sci-Fi", "Adventure"],
              ["Drama"], ["Thriller", "Mystery"], ["Animation", "Children"], ["Crime", "Drama"]]
TAG_PROFILE = {"Comedy": ["funny", "feel-good"], "Romance": ["romantic", "feel-good"], "Horror": ["dark", "violent"], "Thriller": ["twist ending", "psychological"],
               "Sci-Fi": ["space", "time travel", "visually appealing"], "Adventure": ["visually appealing"], "Drama": ["depressing", "slow"],
               "Mystery": ["twist ending", "atmospheric"], "Animation": ["family", "funny"], "Children": ["family"], "Crime": ["heist", "violent"]}


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder (stands in for the ONNX model in unit tests)."""
    model_name = "fake-hash-embedder"

    def encode(self, texts, batch_size=64):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"\w+", t.lower()):
                out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
        out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-9
        return out


def _build_fixture(root: Path) -> None:
    rng = np.random.default_rng(0)
    proc, models = root / "processed", root / "models"
    proc.mkdir(parents=True, exist_ok=True)
    models.mkdir(parents=True, exist_ok=True)
    n = 120
    rows, G = [], np.zeros((n, len(TAGS)), dtype=np.float32)
    special = {0: ["Sci-Fi", "Adventure"], 1: ["Sci-Fi", "Action"], 2: ["Thriller", "Mystery"], 3: ["Comedy", "Romance"]}
    for i in range(n):
        gs = special.get(i, GENRE_SETS[i % len(GENRE_SETS)])
        for g in gs:
            for t in TAG_PROFILE.get(g, []):
                G[i, TAGS.index(t)] = 0.7 + 0.3 * rng.random()
        G[i] += 0.15 * rng.random(len(TAGS))
        G[i] = np.clip(G[i], 0, 1)
        pop = int(rng.integers(40, 50000))
        rows.append(dict(movie_id=1000 + i, imdb_id=f"tt{9000000 + i}", tmdb_id=None, wikidata_id=None,
                         title=["Interstellar", "The Matrix", "Se7en", "Amelie"][i] if i < 4 else f"{gs[0]} Film {i}",
                         original_title=None, year=1960 + (i * 7) % 64, genres=gs, overview=f"A {' '.join(gs).lower()} story number {i}.",
                         runtime=80 + (i * 13) % 100, language="English" if i % 5 else "French", countries=["United States"],
                         directors=[f"Director {i % 15}"], cast=[f"Actor {i % 25}", f"Actor {(i + 3) % 25}"],
                         themes=[TAGS[j] for j in np.argsort(-G[i])[:4]], keywords=[], num_ratings=pop, avg_rating=3.0 + rng.random() * 1.5,
                         bayes_rating=3.0 + rng.random() * 1.2, popularity_pct=0.0, poster_url=None, wiki_url=None))
    df = pd.DataFrame(rows)
    df["popularity_pct"] = df.num_ratings.rank(pct=True)
    df.to_parquet(proc / "movies.parquet", index=False)
    np.save(proc / "genome.npy", G.astype(np.float16))
    (proc / "genome_tags.json").write_text(json.dumps(TAGS))
    from sklearn.decomposition import PCA
    C = PCA(8, random_state=0).fit_transform(G)
    C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
    np.save(models / "content.npy", C.astype(np.float32))
    Q = np.hstack([G, rng.normal(0, 0.05, (n, 4))]).astype(np.float32)
    Q /= np.linalg.norm(Q, axis=0, keepdims=True) + 1e-9
    np.save(models / "item_factors.npy", Q)
    emb = FakeEmbedder()
    from cinemate.ml.embed import movie_text
    np.save(models / "text_emb.npy", emb.encode([movie_text(r) for r in df.itertuples(index=False)]))
    np.save(models / "tag_emb.npy", emb.encode([f"a {t} movie" for t in TAGS]))
    (models / "eval_results.json").write_text(json.dumps({"hybrid_weights": {"content_w": 0.5, "pop_w": 0.25, "cold_content_w": 0.5, "cold_pop_w": 1.0}}))


_build_fixture(_TMP)


@pytest.fixture(scope="session")
def cat():
    from cinemate.ml.catalog import load_catalog, set_catalog
    c = load_catalog(_TMP / "processed", _TMP / "models", embedder=FakeEmbedder())
    set_catalog(c)
    return c


@pytest.fixture(scope="session")
def app_ready(cat):
    from cinemate.etl.load_db import load
    if os.getenv("CINEMATE_TEST_DATABASE_URL"):
        from cinemate import models  # noqa: F401
        from cinemate.db import Base, engine
        Base.metadata.drop_all(engine)
    load()
    from cinemate.main import app
    return app


@pytest.fixture()
def client(app_ready):
    from fastapi.testclient import TestClient

    from cinemate.security import limiter
    limiter.reset()
    with TestClient(app_ready, base_url="http://testserver") as c:
        c.headers.update({"X-Requested-With": "cinemate"})
        yield c


_counter = [0]


def make_user(client, *, adult=True, name=None, discover=True):
    _counter[0] += 1
    n = name or f"user{_counter[0]}"
    body = {"email": f"{n}@example.com", "username": n, "password": "secret123A", "display_name": n.title(),
            "birth_date": "1995-05-05" if adult else f"{pd.Timestamp.today().year - 15}-01-01"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201, r.text
    if discover and adult:
        assert client.patch("/api/me/privacy", json={"discover_enabled": True}).status_code == 200
    return r.json()


@pytest.fixture(scope="session")
def real_cat():
    if not (REAL_DATA / "models" / "item_factors.npy").exists():
        pytest.skip("real artefacts not built (run python -m cinemate.pipeline)")
    from cinemate.ml.catalog import Embedder, load_catalog
    return load_catalog(REAL_DATA / "processed", REAL_DATA / "models",
                        embedder=Embedder(cache_dir=REAL_DATA / "models" / "fastembed", split_dir=REAL_DATA / "models" / "query_encoder") if (REAL_DATA / "models" / "text_emb.npy").exists() else None)


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
