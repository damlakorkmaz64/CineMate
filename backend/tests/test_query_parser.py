from cinemate.ml.query_parser import fold, parse


def test_spec_examples():
    i = parse("Sonunda ters köşe yapan psikolojik gerilim filmi istiyorum.")
    assert "Thriller" in i.genres and "twist ending" in i.themes and "psychological" in i.themes

    i = parse("İki saatten kısa, eğlenceli bir bilim kurgu filmi öner.")
    assert i.genres == ["Sci-Fi"] and i.runtime_max == 120 and "funny" in i.themes

    i = parse("Interstellar benzeri ama daha az bilinen filmler istiyorum.")
    assert i.reference_phrases == ["interstellar"] and i.obscure

    i = parse("Karanlık atmosferli, güçlü kadın karakterlerin olduğu bir film arıyorum.")
    assert {"dark", "atmospheric", "strong female lead"} <= set(i.themes)

    i = parse("Bugün üzgünüm, beni neşelendirecek bir film istiyorum.")
    assert i.mood == "uplift" and "feel-good" in i.themes and "depressing" in i.avoid_themes


def test_negation_and_decades():
    i = parse("90lar komedi, korku olmasın")
    assert i.genres == ["Comedy"] and i.exclude_genres == ["Horror"] and (i.year_min, i.year_max) == (1990, 1999)
    i = parse("a thriller without horror from the 80s")
    assert "Horror" in i.exclude_genres and "Thriller" in i.genres and i.year_min == 1980


def test_runtime_variants():
    assert parse("90 dakikadan kısa komedi").runtime_max == 90
    assert parse("under 2 hours sci-fi").runtime_max == 120
    assert parse("bir buçuk saatten kısa").runtime_max == 90
    assert parse("3 saatten uzun epik").runtime_min == 180


def test_reference_english_and_language():
    i = parse("something like The Matrix but under 2 hours")
    assert i.reference_phrases == ["the matrix"] and i.runtime_max == 120
    i = parse("Japon animasyon filmi 2000 sonrası")
    assert i.language == "Japanese" and i.genres == ["Animation"] and i.year_min == 2000


def test_plain_text_has_no_false_constraints():
    i = parse("yağmurlu bir pazar akşamı için")
    assert not i.genres and not i.runtime_max and not i.year_min and not i.reference_phrases


def test_fold():
    assert fold("İstanbul Şişli Çağrı") == "istanbul sisli cagri"
