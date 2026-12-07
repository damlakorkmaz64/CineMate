"""In-memory catalogue + model artefacts used by the online recommender and matcher."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import EMBED_MODEL, MODEL_DIR, PROCESSED_DIR, poster


class Embedder:
    """Lazy wrapper around a local ONNX sentence-embedding model. No network after first download.

    Two interchangeable back-ends producing the same vectors (same weights, same pooling):
      * split encoder (``models/query_encoder``, built by ``ml.slim_encoder``): the 250k x 384 word-embedding
        table lives in a memory-mapped .npy and only the rows a query touches are paged in; the remaining
        transformer is ~43 MB. Used in production so the API fits a 512 MB container.
      * fastembed (fallback, and for bulk corpus embedding in the pipeline): loads the whole model (~550 MB RSS).
    """

    def __init__(self, model_name: str = EMBED_MODEL, cache_dir: Path = MODEL_DIR / "fastembed",
                 split_dir: Path = MODEL_DIR / "query_encoder") -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.split_dir = split_dir
        self._model = None
        self._split = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding
                self._model = TextEmbedding(self.model_name, cache_dir=str(self.cache_dir))
        return self._model

    def _load_split(self):
        with self._lock:
            if self._split is None:
                import onnxruntime as ort
                import sentencepiece as spm
                so = ort.SessionOptions()
                so.enable_cpu_mem_arena = False  # no allocator arena: RSS returns to baseline after a query
                so.enable_mem_pattern = False
                so.intra_op_num_threads = 1
                # BASIC keeps the fp16 weights as they are; ENABLE_ALL pre-casts them to fp32 copies (+50 MB RSS)
                # for ~35 ms/query of speed we do not need. Output is identical (cosine 1.0).
                so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
                sess = ort.InferenceSession(str(self.split_dir / "encoder.onnx"), so, providers=["CPUExecutionProvider"])
                # SentencePiece (~30 MB) instead of the HF tokenizer.json (~250 MB RSS for the 250k Unigram vocab);
                # ids are identical on 17,820 of 17,821 catalogue texts (one segmentation tie)
                tok = spm.SentencePieceProcessor(model_file=str(self.split_dir / "sentencepiece.bpe.model"))
                table = np.load(self.split_dir / "word_emb.npy", mmap_mode="r")
                self._split = (sess, tok, table)
        return self._split

    def _encode_split(self, texts: list[str], batch_size: int) -> np.ndarray:
        sess, tok, table = self._load_split()
        out = []
        for s in range(0, len(texts), batch_size):
            # XLM-R / fairseq id layout: <s>=0 <pad>=1 </s>=2 <unk>=3, pieces shifted by +1; 128-token limit
            seqs = [[0] + [i + 1 if i > 0 else 3 for i in tok.encode(t)][:126] + [2] for t in texts[s:s + batch_size]]
            width = max(map(len, seqs))
            ids = np.array([q + [1] * (width - len(q)) for q in seqs], dtype=np.int64)
            mask = np.array([[1] * len(q) + [0] * (width - len(q)) for q in seqs], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids),
                    "/embeddings/word_embeddings/Gather_output_0": np.ascontiguousarray(table[ids])}
            h = sess.run(None, feed)[0].astype(np.float32)
            m = mask[..., None].astype(np.float32)
            out.append((h * m).sum(1) / np.maximum(m.sum(1), 1e-9))  # mean pooling over real tokens
        return np.concatenate(out)

    def encode(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        if (self.split_dir / "encoder.onnx").exists():
            X = self._encode_split(texts, batch_size).astype(np.float32)
        else:
            X = np.asarray(list(self._load().embed(texts, batch_size=batch_size)), dtype=np.float32)
        X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
        return X


@dataclass
class Catalog:
    movies: pd.DataFrame          # aligned with matrix rows (idx)
    content: np.ndarray           # [n, 64] PCA tag-genome, L2-normalised
    item_factors: np.ndarray      # [n, k] PureSVD
    genome: np.ndarray            # [n, 1128] float16
    tag_names: list[str]
    text_emb: np.ndarray | None   # [n, d] sentence embeddings (None if not built yet)
    tag_emb: np.ndarray | None    # [1128, d]
    embedder: Embedder | None
    hybrid_weights: dict

    def __post_init__(self) -> None:
        m = self.movies
        self.n = len(m)
        self.movie_ids = m.movie_id.to_numpy()
        self.id_to_idx = {int(mid): i for i, mid in enumerate(self.movie_ids)}
        self.tag_index = {t: i for i, t in enumerate(self.tag_names)}
        self.years = m.year.fillna(0).astype(int).to_numpy()
        self.runtimes = m.runtime.fillna(0).astype(int).to_numpy()
        self.num_ratings = m.num_ratings.to_numpy().astype(np.float32)
        self.bayes = m.bayes_rating.to_numpy().astype(np.float32)
        self.pop_pct = m.popularity_pct.to_numpy().astype(np.float32)
        self.log_pop = np.log1p(self.num_ratings)
        self.languages = m.language.fillna("").to_numpy()
        self.genre_names = sorted({g for gs in m.genres for g in gs})
        gi = {g: i for i, g in enumerate(self.genre_names)}
        self.genre_matrix = np.zeros((self.n, len(self.genre_names)), dtype=np.float32)
        for i, gs in enumerate(m.genres):
            for g in gs:
                self.genre_matrix[i, gi[g]] = 1
        self.genre_index = gi
        self.countries = [set(c) for c in m.countries]
        self.directors = [list(d) for d in m.directors]
        self.cast = [list(c) for c in m.cast]
        self.titles = m.title.tolist()
        self.director_items: dict[str, list[int]] = {}
        self.cast_items: dict[str, list[int]] = {}
        for i, (ds, cs) in enumerate(zip(self.directors, self.cast)):
            for d in ds:
                self.director_items.setdefault(d, []).append(i)
            for a in cs[:5]:
                self.cast_items.setdefault(a, []).append(i)
        # mean taste direction, used to centre user taste vectors for matching
        w = self.log_pop / self.log_pop.sum()
        self.content_mean = (w @ self.content).astype(np.float32)
        self.genome_mean = self.genome.mean(0, dtype=np.float32)

    def genome_cols(self, tags: list[str]) -> tuple[np.ndarray, list[str]]:
        idx = [self.tag_index[t] for t in tags if t in self.tag_index]
        return self.genome[:, idx].astype(np.float32), [self.tag_names[i] for i in idx]

    def movie_brief(self, i: int) -> dict:
        r = self.movies.iloc[i]
        return {"id": int(r.movie_id), "title": r.title, "year": None if pd.isna(r.year) else int(r.year),
                "poster_url": poster(r.poster_url), "genres": list(r.genres), "runtime": None if pd.isna(r.runtime) else int(r.runtime)}


_catalog: Catalog | None = None
_lock = threading.Lock()


def load_catalog(processed: Path = PROCESSED_DIR, models: Path = MODEL_DIR, embedder: Embedder | None = None) -> Catalog:
    movies = pd.read_parquet(processed / "movies.parquet")
    for col in ("genres", "countries", "directors", "cast", "themes", "keywords"):
        movies[col] = movies[col].map(lambda v: list(v) if v is not None else [])
    text_emb = np.load(models / "text_emb.npy") if (models / "text_emb.npy").exists() else None
    tag_emb = np.load(models / "tag_emb.npy") if (models / "tag_emb.npy").exists() else None
    ev = models / "eval_results.json"
    weights = json.loads(ev.read_text())["hybrid_weights"] if ev.exists() else {"content_w": 0.2, "pop_w": 0.1}
    return Catalog(
        movies=movies,
        content=np.load(models / "content.npy"),
        item_factors=np.load(models / "item_factors.npy"),
        genome=np.load(processed / "genome.npy"),
        tag_names=json.loads((processed / "genome_tags.json").read_text()),
        text_emb=text_emb,
        tag_emb=tag_emb,
        embedder=embedder if embedder is not None else (Embedder() if text_emb is not None else None),
        hybrid_weights=weights,
    )


def get_catalog() -> Catalog:
    global _catalog
    if _catalog is None:
        with _lock:
            if _catalog is None:
                _catalog = load_catalog()
    return _catalog


def set_catalog(cat: Catalog | None) -> None:
    """Test hook / hot reload after retraining."""
    global _catalog
    _catalog = cat
