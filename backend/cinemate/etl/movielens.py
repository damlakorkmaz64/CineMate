"""Step 1: download MovieLens 25M (ratings, tags, tag genome, links).

License: GroupLens research license -- free for research/non-commercial use, no redistribution.
We therefore never commit or ship the data; every installation downloads it itself.
"""
from __future__ import annotations

import zipfile

from ..config import RAW_DIR
from .http import download, get

URL = "https://files.grouplens.org/datasets/movielens/ml-25m.zip"
NEEDED = ["movies.csv", "ratings.csv", "links.csv", "genome-scores.csv", "genome-tags.csv", "tags.csv"]


def fetch() -> None:
    target = RAW_DIR / "ml-25m"
    if all((target / n).exists() for n in NEEDED):
        print("[movielens] already extracted")
        return
    md5 = get(URL + ".md5").text.split()[0]
    zpath = download(URL, RAW_DIR / "ml-25m.zip", md5=md5)
    print("[movielens] downloaded + md5 verified")
    with zipfile.ZipFile(zpath) as z:
        for n in NEEDED:
            z.extract(f"ml-25m/{n}", RAW_DIR)
    zpath.unlink()  # disk is tight; the pipeline can re-download
    print("[movielens] extracted")


if __name__ == "__main__":
    fetch()
