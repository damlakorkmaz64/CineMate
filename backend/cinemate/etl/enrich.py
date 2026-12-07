"""Run network enrichment (Wikidata + Wikipedia) for the catalogue movies. Resumable via JSONL caches."""
from __future__ import annotations

import pandas as pd

from ..config import RAW_DIR
from . import wikidata, wikipedia


def catalogue_imdb_ids() -> list[str]:
    ml = RAW_DIR / "ml-25m"
    genome_movies = pd.read_csv(ml / "genome-scores.csv", usecols=["movieId"])["movieId"].unique()
    links = pd.read_csv(ml / "links.csv", dtype={"imdbId": str})
    links = links[links.movieId.isin(genome_movies)]
    return [f"tt{int(i):07d}" for i in links.imdbId.dropna()]


def run() -> None:
    ids = catalogue_imdb_ids()
    wd = wikidata.enrich(ids, RAW_DIR / "wikidata.jsonl")
    titles = [wikipedia.title_from_url(r["article"]) for r in wd.values() if r.get("article")]
    wikipedia.fetch(titles, RAW_DIR / "wikipedia.jsonl")


if __name__ == "__main__":
    run()
