from cinemate.ml.matching import build_profile, compatibility, explain, rating_agreement
from cinemate.ml.recommender import UserTaste


def genre_items(cat, g):
    return [i for i in range(cat.n) if g in cat.movies.genres.iat[i]]


def fan(cat, liked_genre, disliked_genre=None, n=12, offset=0):
    r = {i: 5.0 for i in genre_items(cat, liked_genre)[offset:offset + n]}
    if disliked_genre:
        r.update({i: 1.0 for i in genre_items(cat, disliked_genre)[offset:offset + n // 2]})
    return UserTaste(ratings=r, watched=set(r), favorites=set(list(r)[:2]))


def test_similar_taste_beats_opposite_taste(cat):
    a = build_profile(cat, fan(cat, "Sci-Fi", "Comedy"))
    b = build_profile(cat, fan(cat, "Sci-Fi", "Comedy", offset=1))
    c = build_profile(cat, fan(cat, "Comedy", "Sci-Fi"))
    assert compatibility(a, b)["score"] > compatibility(a, c)["score"] + 15


def test_same_films_opposite_opinions_is_not_a_match(cat):
    """Watching the same films is not enough: one loved, the other hated them."""
    items = genre_items(cat, "Horror")[:12] + genre_items(cat, "Comedy")[:12]
    a = UserTaste(ratings={i: (5.0 if j < 12 else 1.0) for j, i in enumerate(items)}, watched=set(items))
    b = UserTaste(ratings={i: (1.0 if j < 12 else 5.0) for j, i in enumerate(items)}, watched=set(items))
    a2 = UserTaste(ratings={i: (4.5 if j < 12 else 1.5) for j, i in enumerate(items)}, watched=set(items))
    pa, pb, pa2 = (build_profile(cat, t) for t in (a, b, a2))
    assert compatibility(pa, pb)["score"] < 40
    assert compatibility(pa, pa2)["score"] > 70


def test_sparse_profiles_are_not_overconfident(cat):
    """Two people sharing 2 loved films must not get a misleading 90%+."""
    items = genre_items(cat, "Sci-Fi")[:2]
    a = build_profile(cat, UserTaste(ratings={i: 5.0 for i in items}))
    b = build_profile(cat, UserTaste(ratings={i: 5.0 for i in items}))
    comp = compatibility(a, b)
    assert 40 <= comp["score"] <= 70 and comp["confidence"] < 0.5


def test_symmetry_and_bounds(cat):
    a = build_profile(cat, fan(cat, "Drama"))
    b = build_profile(cat, fan(cat, "Thriller"))
    s1, s2 = compatibility(a, b)["score"], compatibility(b, a)["score"]
    assert s1 == s2 and 0 <= s1 <= 100


def test_rating_agreement_significance():
    assert rating_agreement({1: 5}, {1: 5}) == (None, 1)
    v, n = rating_agreement({1: 5, 2: 1, 3: 4, 4: 2}, {1: 5, 2: 1, 3: 4, 4: 2})
    assert n == 4 and v > 0.95


def test_explanations(cat):
    a = build_profile(cat, fan(cat, "Sci-Fi"))
    b = build_profile(cat, fan(cat, "Sci-Fi"))
    reasons = explain(cat, a, b, compatibility(a, b))
    assert reasons and any("favori" in r.lower() or "aynı fikirde" in r for r in reasons)
