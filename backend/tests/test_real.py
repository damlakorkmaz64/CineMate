"""Sanity tests on the REAL catalogue and models (MovieLens 25M + enrichment). Skipped until the pipeline
has been run. They check behaviour that synthetic fixtures cannot: that real requests produce sensible,
filter-respecting, explained results."""
import numpy as np
import pytest

from cinemate.ml.matching import build_profile, compatibility
from cinemate.ml.recommender import Filters, UserTaste, recommend, resolve_titles, similar_movies

pytestmark = pytest.mark.real


def _idx(cat, title):
    got = resolve_titles(cat, [title])
    assert got, f"{title} not in catalogue"
    return got[0]


def _genres(cat, i):
    return set(cat.movies.genres.iloc[i])


def test_catalogue_shape(real_cat):
    assert real_cat.n > 13000
    assert real_cat.content.shape[0] == real_cat.item_factors.shape[0] == real_cat.n


def test_similar_to_interstellar_is_mostly_scifi(real_cat):
    i = _idx(real_cat, "Interstellar")
    sims = similar_movies(real_cat, i, 10)
    sci = sum("Sci-Fi" in _genres(real_cat, real_cat.id_to_idx[m["id"]]) for m in sims)
    assert sci >= 6, [m["title"] for m in sims]


def test_cold_start_query_respects_hard_filters(real_cat):
    res = recommend(real_cat, UserTaste(), "90lar suç filmi, korku olmasın", k=20)
    assert res["items"], "no results"
    for m in res["items"]:
        i = real_cat.id_to_idx[m["id"]]
        g = _genres(real_cat, i)
        assert "Crime" in g and "Horror" not in g, (m["title"], g)
        assert 1990 <= m["year"] <= 1999, (m["title"], m["year"])
        assert m["reasons"], m["title"]


def test_runtime_filter_never_violated(real_cat):
    res = recommend(real_cat, UserTaste(), "eğlenceli bir bilim kurgu, iki saatten kısa", k=20)
    assert res["intent"]["runtime_max"] == 120
    for m in res["items"]:
        assert m["runtime"] is not None and m["runtime"] <= 120, m


def test_reference_query_excludes_the_reference_and_watched(real_cat):
    i = _idx(real_cat, "Interstellar")
    seen = {i, _idx(real_cat, "Inception")}
    t = UserTaste(ratings={j: 5.0 for j in seen})
    res = recommend(real_cat, t, "Interstellar gibi ama daha az bilinen", k=15)
    ids = {real_cat.id_to_idx[m["id"]] for m in res["items"]}
    assert not ids & seen
    pops = np.array([real_cat.movies.popularity_pct.iloc[j] for j in ids])
    assert np.median(pops) <= real_cat.movies.popularity_pct.iloc[i]  # lesser-known than the reference


def test_personalisation_changes_results(real_cat):
    horror = UserTaste(ratings={_idx(real_cat, t): 5.0 for t in ["The Shining", "Alien", "The Exorcist", "Halloween", "Psycho"]})
    family = UserTaste(ratings={_idx(real_cat, t): 5.0 for t in ["Toy Story", "Finding Nemo", "The Lion King", "Up", "Shrek"]})
    a = {m["id"] for m in recommend(real_cat, horror, k=20)["items"]}
    b = {m["id"] for m in recommend(real_cat, family, k=20)["items"]}
    assert len(a & b) <= 4


def test_matching_prefers_similar_taste(real_cat):
    def taste(titles, r=5.0):
        return UserTaste(ratings={_idx(real_cat, t): r for t in titles})
    a = build_profile(real_cat, taste(["The Shining", "Alien", "The Exorcist", "Halloween", "Psycho", "The Thing"]))
    b = build_profile(real_cat, taste(["Alien", "The Thing", "Psycho", "Rosemary's Baby", "Scream", "The Ring"]))
    c = build_profile(real_cat, taste(["Toy Story", "Finding Nemo", "The Lion King", "Up", "Shrek", "Frozen"]))
    assert compatibility(a, b)["score"] > compatibility(a, c)["score"] + 15
