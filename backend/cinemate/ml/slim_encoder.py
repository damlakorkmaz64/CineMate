"""Build the low-memory query encoder used in production (``data/models/query_encoder``).

The multilingual MiniLM ONNX model that fastembed uses (Apache-2.0) keeps a 250,037 x 384 word-embedding
table in RAM, which together with ONNX Runtime and the HF tokenizer costs ~550 MB, more than a free
512 MB container can afford. This script performs a lossless split:

  * ``word_emb.npy``      the embedding table (float16), memory-mapped at runtime: only rows a query uses are read
  * ``encoder.onnx``      the same graph with the table's Gather node removed; it takes the gathered rows as input
  * ``sentencepiece.bpe.model``  the model's original SentencePiece vocabulary (~30 MB in RAM vs ~250 MB)

Vectors are identical to fastembed's (cosine 1.000000 on the test set; token ids match on 17,820 of 17,821
catalogue texts). Revisions are pinned so Docker builds are reproducible.

    python -m cinemate.ml.slim_encoder [--out DIR]        (needs: onnx, requests)
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from ..config import MODEL_DIR

ONNX_REPO, ONNX_REV = "Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q", "faf4aa4225822f3bc6376869cb1164e8e3feedd0"
SPM_REPO, SPM_REV = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
EXPECTED_SHA256 = {
    "encoder.onnx": "87921cef5a2cab1e626e61f5db3088976dd3d7d8d15a313a0aa012bdf73e0826",
    "word_emb.npy": "70801611a16a66f87b523b517ab978c72ea013d689c088e2ad75b179fa47abae",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
}
GATHER = "/embeddings/word_embeddings/Gather"
TABLE = "embeddings.word_embeddings.weight"


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(repo: str, rev: str, name: str) -> bytes:
    """Pinned file from the public Hugging Face Hub (no account or token needed); checked via EXPECTED_SHA256."""
    import requests
    r = requests.get(f"https://huggingface.co/{repo}/resolve/{rev}/{name}", timeout=(15, 300),
                     headers={"User-Agent": "CineMate-deploy"})
    r.raise_for_status()
    return r.content


def build(out: Path = MODEL_DIR / "query_encoder") -> Path:
    """Download the public model (in memory, ~240 MB) and write the split encoder to ``out``."""
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    out.mkdir(parents=True, exist_ok=True)
    (out / "sentencepiece.bpe.model").write_bytes(_download(SPM_REPO, SPM_REV, "sentencepiece.bpe.model"))
    m = onnx.load_from_string(_download(ONNX_REPO, ONNX_REV, "model_optimized.onnx"))
    g = m.graph
    table = next(t for t in g.initializer if t.name == TABLE)
    gather = next(n for n in g.node if n.name == GATHER)
    np.save(out / "word_emb.npy", numpy_helper.to_array(table))
    g.node.remove(gather)
    g.initializer.remove(table)
    g.input.append(helper.make_tensor_value_info(gather.output[0], TensorProto.FLOAT16, ["batch_size", "sequence_length", 384]))
    onnx.save(m, str(out / "encoder.onnx"))
    del m
    for name, want in EXPECTED_SHA256.items():
        got = _sha256(out / name)
        if got != want:
            for f in EXPECTED_SHA256:
                (out / f).unlink(missing_ok=True)
            raise SystemExit(f"[slim_encoder] checksum mismatch for {name}: {got} != {want}")
    print(f"[slim_encoder] wrote {out} (checksums verified)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=MODEL_DIR / "query_encoder")
    build(ap.parse_args().out)
