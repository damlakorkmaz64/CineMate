"""Rule-based intent extraction for Turkish + English film requests.

The parser only pulls out *hard, structured* constraints (runtime, years, genres, negations, language,
reference titles, popularity intent, mood). Free-form meaning ("dark atmosphere", "twist ending") is
handled by the embedding + tag-genome projection in the engine, so the parser can stay small and auditable.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


def norm(s: str) -> str:
    s = s.replace("İ", "i").replace("I", "ı").lower()
    return s.replace("’", "'").replace("`", "'")


def fold(s: str) -> str:
    """ASCII-fold Turkish characters for tolerant matching (ş->s, ı->i ...)."""
    s = norm(s).replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


GENRES = {
    "Horror": ["korku", "horror", "dehset"],
    "Comedy": ["komedi", "comedy", "komik", "funny", "guldur"],
    "Sci-Fi": ["bilim kurgu", "bilimkurgu", "bilim-kurgu", "sci-fi", "scifi", "science fiction"],
    "Thriller": ["gerilim", "thriller", "gerilimli"],
    "Drama": ["dram", "drama"],
    "Action": ["aksiyon", "action"],
    "Adventure": ["macera", "adventure"],
    "Animation": ["animasyon", "animation", "animated", "cizgi film", "anime"],
    "Romance": ["romantik", "romance", "romantic", "ask filmi", "love story"],
    "Documentary": ["belgesel", "documentary"],
    "Crime": ["suc", "crime", "polisiye", "gangster", "mafya"],
    "Fantasy": ["fantastik", "fantasy", "fantezi"],
    "Mystery": ["gizem", "mystery", "gizemli", "dedektif"],
    "Musical": ["muzikal", "musical"],
    "War": ["savas", "war film", "war movie"],
    "Western": ["western", "kovboy"],
    "Children": ["cocuk", "aile filmi", "family", "kids"],
    "Film-Noir": ["kara film", "film noir", "film-noir", "noir"],
}

LANGS = {  # (Wikidata language label, country)
    "turk": ("Turkish", "Turkey"), "turkish": ("Turkish", "Turkey"),
    "japon": ("Japanese", "Japan"), "japanese": ("Japanese", "Japan"),
    "kore": ("Korean", "South Korea"), "korean": ("Korean", "South Korea"),
    "fransiz": ("French", "France"), "french": ("French", "France"),
    "ispanyol": ("Spanish", "Spain"), "spanish": ("Spanish", "Spain"),
    "italyan": ("Italian", "Italy"), "italian": ("Italian", "Italy"),
    "alman": ("German", "Germany"), "german": ("German", "Germany"),
    "hint filmi": ("Hindi", "India"), "hintce": ("Hindi", "India"), "bollywood": ("Hindi", "India"), "indian": ("Hindi", "India"),
    "cin": ("Mandarin Chinese", "People's Republic of China"), "chinese": ("Mandarin Chinese", "People's Republic of China"),
    "iran": ("Persian", "Iran"), "iranian": ("Persian", "Iran"),
    "rus": ("Russian", "Russia"), "russian": ("Russian", "Russia"),
    "isvec": ("Swedish", "Sweden"), "swedish": ("Swedish", "Sweden"),
    "danimarka": ("Danish", "Denmark"), "danish": ("Danish", "Denmark"),
    "ingiliz": ("English", "United Kingdom"), "british": ("English", "United Kingdom"),
}

# Explicit TR/EN phrase -> MovieLens tag-genome tags. Embedding similarity covers the long tail.
THEMES = {
    "ters kose": ["twist ending", "plot twist", "surprise ending"], "sonu sasirtan": ["twist ending", "surprise ending"],
    "twist": ["twist ending", "plot twist"], "sasirtici": ["twist ending", "plot twist"],
    "psikolojik": ["psychological", "psychology", "mental illness"], "psychological": ["psychological"],
    "karanlik": ["dark", "atmospheric", "bleak"], "dark": ["dark"], "atmosfer": ["atmospheric"],
    "guclu kadin": ["heroine", "kick-butt women", "women"], "strong female": ["heroine", "kick-butt women", "women"],
    "kadin karakter": ["heroine", "women"], "female lead": ["heroine", "women"], "zaman yolculugu": ["time travel"], "time travel": ["time travel"],
    "uzay": ["space", "space travel", "astronauts"], "space": ["space", "space travel"],
    "distopya": ["dystopia"], "dystopi": ["dystopia"], "yapay zeka": ["artificial intelligence"], "robot": ["robots"],
    "gercek hikaye": ["based on a true story", "true story"], "true story": ["based on a true story"],
    "akil oyunu": ["mindfuck", "complicated", "nonlinear"], "kafa yakan": ["mindfuck", "cerebral", "complicated"],
    "mind-bending": ["mindfuck", "cerebral"], "mind bending": ["mindfuck", "cerebral"],
    "duygusal": ["emotional", "touching", "tear jerker"], "aglatan": ["tear jerker", "sad"], "huzunlu": ["sad", "melancholic"],
    "eglenceli": ["funny", "entertaining", "fun movie"], "fun": ["fun movie", "funny", "entertaining"],
    "sicak": ["feel-good", "heartwarming"], "feel good": ["feel-good"], "feel-good": ["feel-good"],
    "romantik komedi": ["romantic comedy"], "kara mizah": ["dark comedy", "black comedy"], "dark comedy": ["dark comedy"],
    "gorsel": ["visually appealing", "stylized", "beautifully filmed"], "gorsel sölen": ["visually appealing"],
    "gorsel solen": ["visually appealing", "visually stunning"], "felsefi": ["philosophical", "thought-provoking"],
    "dusunduren": ["thought-provoking", "philosophical"], "thought-provoking": ["thought-provoking"],
    "intikam": ["revenge"], "revenge": ["revenge"], "soygun": ["heist"], "heist": ["heist"],
    "seri katil": ["serial killer"], "serial killer": ["serial killer"], "zombi": ["zombies"], "zombie": ["zombies"],
    "vampir": ["vampire", "vampires"], "uzayli": ["aliens", "alien invasion"], "alien": ["aliens"],
    "buyume": ["coming of age"], "coming of age": ["coming of age"], "dostluk": ["friendship"], "friendship": ["friendship"],
    "aile": ["family", "family drama"], "yavas": ["slow"], "gerilimli": ["suspense", "tense"], "suspense": ["suspense"],
    "kiyamet": ["apocalypse", "post-apocalyptic"], "post-apocalyptic": ["post-apocalyptic"], "gizemli": ["mystery"],
    "absurd": ["absurd", "surreal"], "absurt": ["absurd", "surreal"], "gercekustu": ["surreal"], "surreal": ["surreal"],
    "nostalji": ["nostalgic"], "muzik": ["music", "great soundtrack"], "bagimsiz": ["independent film", "indie"],
    "kult": ["cult film", "cult classic"], "cult": ["cult film", "cult classic"], "epik": ["epic"], "epic": ["epic"],
}

MOODS = {
    "uplift": ["uzgun", "mutsuz", "moralim bozuk", "neselendir", "nesemi", "keyfim yok", "cheer me up", "i'm sad", "im sad",
               "i am sad", "feeling down", "depressed", "neselendirecek", "gulumset", "moral"],
    "cozy": ["rahatla", "kafa dagit", "hafif", "relax", "light-hearted", "lighthearted", "chill"],
    "thrill": ["heyecan", "adrenalin", "adrenaline", "edge of my seat", "nefes kesen"],
}
MOOD_TAGS = {
    "uplift": ["feel-good", "funny", "inspirational", "heartwarming", "happy ending", "good soundtrack"],
    "cozy": ["feel-good", "light", "cute", "funny"],
    "thrill": ["suspense", "tense", "action packed", "fast paced"],
}
MOOD_AVOID = {"uplift": ["depressing", "bleak", "sad", "disturbing", "tragedy"], "cozy": ["disturbing", "violent", "brutal"], "thrill": ["slow"]}

OBSCURE = ["az bilinen", "daha az bilinen", "bilinmeyen", "kesfedilmemis", "gizli kalmis", "hidden gem", "underrated", "obscure",
           "less known", "lesser known", "lesser-known", "less popular", "pek bilinmeyen", "underground", "kiyida kosede"]
POPULAR = ["populer", "popular", "herkesin bildigi", "blockbuster", "gise", "mainstream", "en cok izlenen"]
NEG_AFTER = r"(?:olmasin|olmayan|degil|haric|istemiyorum|disinda|yok)"
NEG_BEFORE = r"(?:no|not|without|except|non|avoid|but not)"
REF_TR = re.compile(r"(?:^|[,.;!?]\s*|\b)([\w'’:.\- &]{2,60}?)\s+(?:benzeri|gibi|tarzi|tadinda|ayarinda|kafasinda)\b")
REF_EN = re.compile(r"\b(?:like|similar to|in the vein of|reminiscent of)\s+([\w'’:.\- &]{2,60}?)(?=\s*(?:,|\.|;|\bbut\b|\bwith\b|\band\b|$))")
QUOTED = re.compile(r"[\"“”']([^\"“”']{2,80})[\"“”']")
STOP_PREFIX = re.compile(r"^(?:bana|bir|biraz|daha|cok|tam|sanki|aynen|i want|movies|films|a film|a movie|something|bana bir)\s+")


@dataclass
class Intent:
    text: str
    genres: list[str] = field(default_factory=list)
    exclude_genres: list[str] = field(default_factory=list)
    runtime_max: int | None = None
    runtime_min: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    language: str | None = None
    country: str | None = None
    reference_phrases: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)
    theme_groups: list[list[str]] = field(default_factory=list)  # one group of synonym tags per concept asked for
    avoid_themes: list[str] = field(default_factory=list)
    mood: str | None = None
    obscure: bool = False
    popular: bool = False

    @property
    def has_constraints(self) -> bool:
        return bool(self.genres or self.exclude_genres or self.runtime_max or self.runtime_min or self.year_min
                    or self.year_max or self.language or self.reference_phrases or self.themes or self.mood or self.obscure)


def _num(token: str) -> float | None:
    words = {"bir": 1, "one": 1, "iki": 2, "two": 2, "uc": 3, "three": 3, "bucuk": 1.5, "a": 1, "an": 1}
    token = token.replace(",", ".")
    try:
        return float(token)
    except ValueError:
        return words.get(token)


def parse(text: str) -> Intent:
    t = fold(text)
    it = Intent(text=text.strip())

    # --- runtime
    m = re.search(r"(\d+(?:[.,]\d)?|bir|iki|uc|one|two|three|a|an)\s*(?:bucuk\s*)?(saat|hours?|hrs?|h\b|dakika|dk|minutes?|mins?)\w*\s*"
                  r"(?:dan|den|tan|ten)?\s*(kisa|az|alti|altinda|asmayan|gecmeyan|gecmeyen|or less|max|uzun|fazla|ustu|ustunde)?", t)
    pre = re.search(r"(under|less than|shorter than|at most|below|over|more than|longer than|at least)\s+(\d+(?:[.,]\d)?|one|two|three|an?)\s*(hours?|hrs?|minutes?|mins?)", t)
    if pre:
        n = _num(pre.group(2)) or 0
        mins = int(n * 60) if pre.group(3).startswith("h") else int(n)
        if pre.group(1) in ("over", "more than", "longer than", "at least"):
            it.runtime_min = mins
        else:
            it.runtime_max = mins
    elif m and m.group(3):
        n = _num(m.group(1)) or 0
        if "bucuk" in m.group(0):
            n += 0.5
        mins = int(n * 60) if m.group(2).startswith(("saat", "h")) else int(n)
        if m.group(3) in ("uzun", "fazla", "ustu", "ustunde"):
            it.runtime_min = mins
        else:
            it.runtime_max = mins
    if it.runtime_max is None and re.search(r"\b(kisa bir film|kisa film|short film|quick watch|kisa surel)", t):
        it.runtime_max = 100

    # --- years / decades
    dec = re.search(r"\b(?:19|20)?(\d)0\s*'?\s*(?:lar|ler|s)\b", t)
    if dec:
        d = int(dec.group(1))
        full = re.search(r"\b(19|20)\d0", dec.group(0))
        century = int(full.group(1)) * 100 if full else (1900 if d >= 3 else 2000)
        it.year_min, it.year_max = century + d * 10, century + d * 10 + 9
    m = re.search(r"\b((?:19|20)\d{2})\s*(?:sonrasi|sonra|ve sonrasi|\+|or later|onwards|and later)", t) or re.search(r"\b(?:after|since)\s+((?:19|20)\d{2})", t)
    if m:
        it.year_min = int(m.group(1))
    m = re.search(r"\b((?:19|20)\d{2})\s*(?:oncesi|once|or earlier)", t) or re.search(r"\b(?:before)\s+((?:19|20)\d{2})", t)
    if m:
        it.year_max = int(m.group(1))
    if re.search(r"\b(yeni|guncel|son yillar|recent|new release|modern)\b", t) and not it.year_min:
        it.year_min = 2012
    if re.search(r"\b(eski|klasik film|classic|old movie|nostaljik)\b", t) and not it.year_max:
        it.year_max = 1985

    # --- genres (+ negations)
    for g, words in GENRES.items():
        for w in words:
            for mm in re.finditer(rf"\b{re.escape(w)}\w*", t):
                after = t[mm.end(): mm.end() + 25]
                before = t[max(0, mm.start() - 15): mm.start()]
                if re.match(rf"\s*(?:filmi|filmleri|turu|ogesi|sahnesi)?\s*{NEG_AFTER}", after) or re.search(rf"\b{NEG_BEFORE}\s*$", before):
                    if g not in it.exclude_genres:
                        it.exclude_genres.append(g)
                elif g not in it.genres and g not in it.exclude_genres:
                    it.genres.append(g)
    # "romantik komedi" etc. are fine; "kara film" must not trigger Drama/Comedy noise; "suç" vs "suçlu" ok.
    if "Film-Noir" in it.genres and "kara mizah" in t:
        it.genres.remove("Film-Noir")
    if "kara mizah" in t or "dark comedy" in t or "black comedy" in t:
        it.genres = [g for g in it.genres if g != "Film-Noir"]

    # --- language / country
    for key, (lang, country) in LANGS.items():
        if re.search(rf"\b{key}(?:ce|ca|ya|ye)?\b", t):
            it.language, it.country = lang, country
            break

    # --- themes, mood, popularity
    for phrase, tags in THEMES.items():
        if re.search(rf"\b{re.escape(phrase)}", t):
            neg = re.search(rf"{re.escape(phrase)}\w*\s*(?:filmi|olan)?\s*{NEG_AFTER}", t) or re.search(rf"\b{NEG_BEFORE}\s+{re.escape(phrase)}", t)
            target = it.avoid_themes if neg else it.themes
            new = [tag for tag in tags if tag not in target]
            target.extend(new)
            if not neg and new:
                it.theme_groups.append(new)
    for mood, words in MOODS.items():
        if any(re.search(rf"\b{re.escape(w)}", t) for w in words):
            it.mood = mood
            break
    if it.mood:
        mood_new = [x for x in MOOD_TAGS[it.mood] if x not in it.themes]
        it.themes += mood_new
        if mood_new:
            it.theme_groups.append(mood_new)
        it.avoid_themes += [x for x in MOOD_AVOID[it.mood] if x not in it.avoid_themes]
    it.obscure = any(w in t for w in OBSCURE)
    it.popular = not it.obscure and any(re.search(rf"\b{w}", t) for w in POPULAR)

    # --- reference titles: quoted, "X benzeri / X gibi", "like X"
    refs = [q.strip() for q in QUOTED.findall(text)]
    for rx in (REF_TR, REF_EN):
        for mm in rx.finditer(t):
            phrase = STOP_PREFIX.sub("", mm.group(1).strip(" ,.'"))
            phrase = re.split(r"\b(?:ve|and|ama|but|bir|ile)\b", phrase)[-1].strip() if len(phrase.split()) > 5 else phrase
            if phrase and phrase not in ("bu", "this", "that", "su", "onun", "bunun", "film", "filmler"):
                refs.append(phrase)
    it.reference_phrases = list(dict.fromkeys(r for r in refs if len(r) >= 2))
    return it
