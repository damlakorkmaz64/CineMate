import numpy as np

from cinemate.ml.models import mmr
from cinemate.ml.recommender import Filters, UserTaste, joint_recommend, recommend, similar_movies


def idx_with(cat, genre):
    return [i for i in range(cat.n) if genre in cat.movies.genres.iat[i]]


def horror_fan(cat):
    h = idx_with(cat, "Horror")
    return UserTaste(ratings={i: 5.0 for i in h[:8]})


def test_excludes_watched_by_default(cat):
    t = horror_fan(cat)
    ids = {cat.id_to_idx[m["id"]] for m in recommend(cat, t, k=30)["items"]}
    assert not ids & t.seen
    ids_incl = {cat.id_to_idx[m["id"]] for m in recommend(cat, t, filters=Filters(include_watched=True), k=60)["items"]}
    assert ids_incl & t.seen


def test_personal_feed_follows_taste(cat):
    items = recommend(cat, horror_fan(cat), k=8, diversify=False)["items"]
    assert sum("Horror" in m["genres"] for m in items) >= 4


def test_request_overrides_history(cat):
    """A horror fan asking for a comedy today gets comedies."""
    res = recommend(cat, horror_fan(cat), "bugün komedi istiyorum", k=10)
    assert res["items"] and all("Comedy" in m["genres"] for m in res["items"])
    assert res["intent"]["genres"] == ["Comedy"]


def test_hard_filters(cat):
    f = Filters(runtime_max=110, year_min=1990, exclude_genres=["Drama"], languages=["English"])
    for m in recommend(cat, UserTaste(), filters=f, k=30)["items"]:
        i = cat.id_to_idx[m["id"]]
        assert m["runtime"] <= 110 and m["year"] >= 1990 and "Drama" not in m["genres"] and cat.languages[i] == "English"


def test_query_constraints_respected(cat):
    for m in recommend(cat, UserTaste(), "iki saatten kısa bilim kurgu", k=10)["items"]:
        assert "Sci-Fi" in m["genres"] and m["runtime"] <= 120


def test_reference_title(cat):
    res = recommend(cat, UserTaste(), "Interstellar benzeri filmler", k=5)
    assert res["intent"]["references"] == ["Interstellar"]
    assert sum("Sci-Fi" in m["genres"] for m in res["items"]) >= 3


def test_every_item_has_reasons(cat):
    for q in (None, "ters köşeli gerilim", "Interstellar gibi"):
        for m in recommend(cat, horror_fan(cat), q, k=10)["items"]:
            assert m["reasons"] and all(r["text"] for r in m["reasons"])


def test_cold_start_returns_popular_and_genre(cat):
    res = recommend(cat, UserTaste(fav_genres=["Animation"]), k=10)
    assert len(res["items"]) == 10
    assert sum("Animation" in m["genres"] for m in res["items"]) >= 3


def test_not_interested_is_never_recommended(cat):
    t = UserTaste(not_interested=set(range(0, cat.n, 2)))
    for m in recommend(cat, t, k=40)["items"]:
        assert cat.id_to_idx[m["id"]] % 2 == 1


def test_hidden_gems_filter(cat):
    from cinemate.ml.recommender import GEM_MAX_POP, GEM_MIN_RATINGS
    items = recommend(cat, UserTaste(), "az bilinen bir film", k=10)["items"]
    assert items
    for m in items:
        i = cat.id_to_idx[m["id"]]
        assert cat.pop_pct[i] <= GEM_MAX_POP and cat.num_ratings[i] >= GEM_MIN_RATINGS


def test_mmr_reduces_redundancy(cat):
    # adversarial ranking: the 10 most relevant films are all from one genre cluster
    cand = np.array(sorted(range(cat.n), key=lambda i: (cat.movies.genres.iat[i] != ["Horror"], i)))
    rel = np.linspace(1, 0.9, cat.n).astype(np.float32)
    plain = list(cand[:10])
    div = mmr(cand, rel, cat.content, 10, lam=0.6)
    ild = lambda ids: 1 - float(np.mean(cat.content[ids] @ cat.content[ids].T))
    assert ild(div) > ild(plain) + 0.2
    assert len(set(div)) == 10


def test_similar_movies(cat):
    out = similar_movies(cat, 0, 6)
    assert len(out) == 6 and all(m["id"] != int(cat.movie_ids[0]) for m in out)


def test_joint_recommendation_is_fair_and_unseen(cat):
    a = UserTaste(ratings={i: 5.0 for i in idx_with(cat, "Sci-Fi")[:6]})
    b = UserTaste(ratings={i: 5.0 for i in idx_with(cat, "Comedy")[:6]})
    res = joint_recommend(cat, a, b, ("A", "B"), k=8)
    assert res["items"]
    for m in res["items"]:
        i = cat.id_to_idx[m["id"]]
        assert i not in a.seen and i not in b.seen
        assert min(m["fit"].values()) >= 30  # neither person is sacrificed
        assert len(m["reasons"]) == 2
