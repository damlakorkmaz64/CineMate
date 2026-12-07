# Model report

CineMate has two learning problems:

1. **User → film:** personalised recommendation, optionally steered by a natural-language request.
2. **User → user:** taste compatibility for friend matching, plus film recommendations for a matched pair.

No component depends on an LLM or a paid API. Everything is classical, explainable ML that runs on a CPU.
Methods were chosen and tuned with offline evaluation on MovieLens 25M; the numbers below come from
`data/models/eval_results.json` and `data/models/matching_eval.json`, which the evaluation scripts write.

---

## 1. Film recommendation

### 1.1 Signals

| Signal | Model | Notes |
|---|---|---|
| Collaborative | **PureSVD** (Cremonesi et al. 2010) on the 162k × 13.8k rating matrix, k = 64, raw stars | New or in-app users are **folded in** (`score = r_u Q Qᵀ`): no retraining needed to personalise. |
| Content | **Tag genome** (1,128 tag relevances per film) → PCA-64, L2-normalised | User profile = Σ (rating − personal mean) · content vector; disliked films push away. |
| Popularity | log(#ratings) | A strong prior for thin profiles. |
| Quality | Bayesian average rating (m = 50) | Used as a light tie-breaker. |
| People | Director and top-cast overlap with liked films (Wikidata) | Inverted indexes. |
| Explicit prefs | Favourite genres, preferred languages, discovery mode (mainstream / balanced / explorer) | Weight fades as ratings accumulate. |
| Negative | Content similarity > 0.75 to disliked or "not interested" films | Penalty. |

**Hybrid:** `z(SVD) + c·z(content) + p·z(log pop)`. Two weight sets are tuned on validation users: *warm*
(full profiles) and *cold* (the first 5 ratings). Production blends them with
`conf = clip((n − 5)/25, 0, 1)`, so 5 ratings uses the cold weights and 30+ uses the warm ones. With zero
ratings, the model uses genre picks plus popularity.

### 1.2 Natural-language requests

A request is understood by three cooperating parts. None of them is a generative model.

1. **Rule-based TR/EN parser** (`query_parser.py`). It extracts hard constraints (genres with negation such as
   "korku olmasın" or "no horror", decades and year ranges, runtime such as "2 saatten kısa", language with
   Turkish suffixes, minimum rating), soft intents (themes, mood such as "bugün üzgünüm, moralimi düzelt"),
   obscure or popular preference, and reference films ("Interstellar gibi", "like Se7en", quoted titles).
2. **Multilingual sentence embeddings** (paraphrase-multilingual-MiniLM-L12-v2, ONNX via fastembed). This model
   gives semantic similarity between the request and each film's text (title, genres, themes, keywords,
   Wikipedia overview), and works for Turkish requests over English text.
3. **Zero-shot projection onto genome tags.** The request embedding is matched against the 1,128 genome tag
   embeddings ("a {tag} movie"). The top tags (similarity ≥ 0.42) become a weighted genome query, which is
   precise because genome relevances are learned from user tagging. For example, "twist ending psychological
   thriller" activates *twist ending*, *psychological*, *mindfuck*, and so on.

**Combining requested concepts.** Each concept the parser recognises ("karanlık", "güçlü kadın karakter")
maps to a group of genome tags. A concept's score is its best synonym (max over the group), except for a
**mood**, whose tags describe it jointly (mean). Concepts are combined as a **soft AND**: ½·mean + ½·min.
So "dark atmosphere **and** strong female lead" needs both, instead of filling the list with the more
common "dark" films. Zero-shot projected tags only refine this, at half weight.

Query relevance = 0.45·semantic + 0.7·concepts (soft AND) + 0.35·projected tags + reference similarity
(content 0.8 + CF 0.35) + 0.3·genre match − avoided themes (e.g. *depressing*, *bleak* for an uplift mood).

Two issues were found while checking real requests and fixed (each now has a regression test in
`test_real.py`):
* Five parser targets did not exist in the genome ("strong female lead", "tearjerker", "uplifting", ...) and
  were silently dropped. All parser vocabulary is now checked against the genome.
* A plain weighted mean of tags behaved like OR and let "funny" pull dark comedies into "cheer me up".

**Final score with a request:** `1.0·z(query) + 0.35·z(personal) + 0.2·z(quality) + discovery prior`.
The current request dominates and your history breaks ties. Without a request:
`z(personal) + 0.15·z(quality) + prior`.

**Hard filters** are a boolean mask applied before ranking, so they can never be violated. They cover
genre include and exclude, years, runtime (films with unknown runtime are excluded when a runtime filter
is set), language, minimum rating, the popularity cap for "hidden gems", and already watched or "not
interested" films.

### 1.3 Diversity, novelty, serendipity, explanations

* **MMR re-ranking** (λ = 0.8) on content vectors removes near-duplicates (several sequels, the same subgenre).
* **Serendipity:** personal feeds reserve ~15% of slots for films below the median popularity, spread
  through the list.
* The **discovery mode** shifts the popularity prior (explorer −0.35σ, mainstream +0.25σ). "Az bilinen" or
  "lesser-known" in a request adds a stronger shift.
* "Hidden gems" / "az bilinen" = outside the 15% most-rated films, with ≥ 50 ratings, plus extra quality weight.
  (Every genome film is already fairly well known, so a stricter cap left mostly TV miniseries.) Works over
  200 minutes, mostly miniseries, and entries without a release year are softly demoted unless a long
  runtime is requested.
* **Explanations** are generated from the signals that actually drove the score: the reference film and the
  shared genome tags, matched request themes, the most similar liked film, a director or actor you rated
  highly, your favourite genre, or "lesser-known but highly rated". Every item has at least one reason.
* **Learning over time:** every rating, favourite and "not interested" changes the fold-in immediately.
  Impression and click events are logged (`rec_events`) for future implicit-feedback training.

### 1.4 Offline evaluation

**Protocol (strong generalisation, no leakage):**

* 1,476 validation users and 3,928 test users are **removed from training entirely**.
* Each held-out user's ratings are sorted by time: the first 80% form the profile, the last 20% the target
  (no temporal leakage within a user).
* Relevant = target rating ≥ 4. Profile items are excluded from rankings. Cut-off K = 10.
* Hybrid weights are chosen on validation users only and reported on test users.
* Metrics: Precision@10, Recall@10, NDCG@10. **Coverage** is the share of the catalogue recommended to
  anyone. **Diversity** is intra-list distance on content vectors. **Novelty** is the mean self-information
  −log₂ p(item) in bits (higher means less popular).

**Warm users (full profiles), test set:**

| Model | P@10 | R@10 | NDCG@10 | Coverage | Diversity | Novelty |
|---|---|---|---|---|---|---|
| Popularity (baseline) | 0.0583 | 0.0561 | 0.0737 | 0.011 | 0.448 | 8.64 |
| Top-rated Bayesian (baseline) | 0.0241 | 0.0255 | 0.0250 | 0.003 | 0.301 | 11.32 |
| Content only (tag genome) | 0.0129 | 0.0114 | 0.0157 | **0.424** | 0.275 | **14.72** |
| PureSVD binary, k=64 | 0.0898 | 0.0949 | 0.1151 | 0.080 | 0.643 | 9.81 |
| PureSVD rating, k=32 | 0.1009 | 0.1029 | 0.1293 | 0.062 | 0.582 | 9.57 |
| PureSVD rating, **k=64** | 0.1024 | 0.1060 | 0.1334 | 0.075 | 0.625 | 9.86 |
| PureSVD rating, k=128 | 0.0947 | 0.0968 | 0.1237 | 0.088 | 0.670 | 10.24 |
| PureSVD rating, k=256 | 0.0827 | 0.0854 | 0.1094 | 0.105 | **0.714** | 10.71 |
| PureSVD mean-centred, k=64 | 0.0848 | 0.0740 | 0.1086 | 0.047 | 0.659 | 9.74 |
| **Hybrid** (SVD + 1.5·content + 0.25·pop) | **0.1078** | **0.1121** | **0.1395** | 0.077 | 0.577 | 9.87 |
| **Hybrid + MMR (production)** | 0.1068 | 0.1099 | 0.1382 | 0.078 | 0.604 | 9.87 |

Findings:

* The hybrid beats the popularity baseline by **+89% NDCG@10** and the best single model (PureSVD k=64) by **+4.6%**.
* PureSVD on raw stars beats binary (+16%) and mean-centred (+23%) variants. k = 64 is the sweet spot;
  larger k trades accuracy for coverage and novelty.
* Content alone is weak on accuracy but has the highest coverage and novelty. In the hybrid it adds
  accuracy *and* is what makes text and theme requests possible.
* MMR costs 0.9% NDCG and buys +4.7% intra-list diversity. We keep it because users see a list, not a metric.

**Cold start (only the first 5 ratings), test set:**

| Model | P@10 | R@10 | NDCG@10 | Coverage | Diversity | Novelty |
|---|---|---|---|---|---|---|
| Popularity | **0.0335** | **0.0406** | **0.0434** | 0.0011 | 0.434 | 8.49 |
| PureSVD | 0.0242 | 0.0289 | 0.0326 | 0.064 | 0.575 | 9.75 |
| Hybrid with warm weights | 0.0262 | 0.0317 | 0.0355 | **0.073** | 0.544 | **9.78** |
| **Hybrid with cold weights (2.0 / 4.0, production)** | 0.0280 | 0.0341 | 0.0377 | 0.057 | 0.532 | 9.55 |
| *(Hybrid, unconstrained cold optimum 1.0 / 10.0, earlier run)* | *0.0299* | *0.0363* | *0.0395* | *0.033* | *0.545* | *9.18* |

**Honest finding: with only 5 ratings, plain popularity has the best NDCG.** It recommends the same ~15
films to everybody (coverage 0.1%). On validation, NDCG keeps rising as the popularity weight grows,
because MovieLens test targets are themselves popularity-biased: people rate what they watched, and they
watch popular films. Taking that optimum would turn onboarding into a generic top chart and override the
user's genre choices and "explorer" mode. So the cold popularity weight is **capped at 4.0** (a product
constraint written into `evaluate.py`). That keeps **87% of popularity's NDCG with 52× its coverage**, and
personalisation takes over smoothly as ratings accumulate. Onboarding also asks for genres and a discovery
mode, which this offline protocol cannot measure.

### 1.5 Behavioural checks on the real catalogue (`tests/test_real.py`)

* Similar to *Interstellar* → mostly sci-fi.
* "90lar suç filmi, korku olmasın" → only 1990s Crime films, no Horror, each with a reason.
* "eğlenceli bir bilim kurgu, iki saatten kısa" → never a film over 120 minutes or with unknown runtime.
* "Interstellar gibi ama daha az bilinen" → excludes the reference and watched films; less popular than the reference.
* A horror fan and a family-film fan get almost disjoint lists (≤ 4 of 20 shared).
* "güçlü kadın karakterli" → female-led films; "karanlık atmosferli, güçlü kadın karakterli" → films that are both.
* "bugün üzgünüm, beni neşelendir" → feel-good films (median feel-good relevance ≥ 0.6, dark ≤ 0.3).
* Every genome tag the parser can emit exists in the genome.

**Example requests (new user with no ratings, top 5, real catalogue):**

| Request | Parsed | Top results |
|---|---|---|
| “Sonunda ters köşe yapan psikolojik gerilim” | genres: Thriller; themes: twist ending, plot twist, surprise ending, psychological | Memento (2000), The Machinist (2004), Fight Club (1999), Old Boy (2003), Shutter Island (2010) |
| “İki saatten kısa, eğlenceli bir bilim kurgu” | genres: Sci-Fi; runtime_max: 120; themes: funny, entertaining, fun movie, science | Back to the Future Part II (1989), Back to the Future (1985), Source Code (2011), Edge of Tomorrow (2014), The Time Machine (1960) |
| “Interstellar benzeri ama daha az bilinen” | references: Interstellar; hidden_gems: True | I Origins (2014), Eva (2011), Cargo (2009), Planet Earth II (2016), Coherence (2013) |
| “Karanlık atmosferli, güçlü kadın karakterli film” | themes: dark, atmospheric, bleak, heroine | 3 Women (1977), Raise the Red Lantern (1991), Kill Bill: Vol. 2 (2004), The Crow (1994), Onibaba (1964) |
| “Bugün üzgünüm, beni neşelendir” | mood: uplift; themes: feel-good, funny, inspirational, heartwarming | Intouchables (2011), Forrest Gump (1994), Despicable Me (2010), Amelie (2001), It's a Wonderful Life (1946) |
| “90lar suç filmi, korku olmasın” | genres: Crime; exclude_genres: Horror; year_min: 1990; year_max: 1999; themes: crime, organized crime, gratuitous violence, crime gone awry | Goodfellas (1990), L.A. Confidential (1997), The Usual Suspects (1995), Reservoir Dogs (1992), Pulp Fiction (1994) |
| “a slow, beautiful Japanese animated film” | genres: Animation; languages: Japanese; themes: japan, japanese, tokyo, anime | Princess Mononoke (1997), The Tale of Princess Kaguya (2013), Akira (1988), Millennium Actress (2001), Tokyo Godfathers (2003) |

Median latency on a laptop CPU: ~10–25 ms per request (the first request loads the embedding model, ~1.5 s).

---

## 2. Friend matching (user → user)

### 2.1 Compatibility score

For two users A and B the score combines components in [0, 1]:

| Component | Weight | Definition |
|---|---|---|
| **Rating agreement** | 0.22 × n/(n+8) | On co-rated films (≥ 2): 1 − mean absolute star difference / 4; from 4 films on, averaged 50/50 with the Pearson correlation mapped to [0, 1]. **Significance-weighted** by the number of co-rated films n (Herlocker et al. 1999), so 2 identical ratings cannot dominate. |
| Taste vector | 0.26 | Cosine of rating-weighted content profiles (stars centred at 3, so dislikes count negatively; catalogue mean removed). Works with **no** common films. |
| CF vector | 0.16 | Cosine of fold-in user vectors in SVD space with the first factor dropped (it mostly encodes popularity). |
| Liked overlap | 0.12 × m/(m+8) | Jaccard of liked films (×4, capped). Weight shrunk by the number of co-*watched* films m. |
| Genre | 0.12 | Cosine of the genre counts of liked films. |
| People | 0.06 | Overlap of directors and recurring actors in liked films. |
| Discovery appetite | 0.06 | Similarity of the two users' mean popularity percentile of watched films (mainstream vs. explorer). |

The weighted mean (over available components) is **stretched** from [0.45, 0.85] to [0, 1], then **shrunk
toward 50%** by a confidence factor `sqrt(min(|A|, |B|)/30) · (0.75 + 0.25·min(1, n/10))`. Thin profiles
or little overlap therefore give cautious, mid-range scores instead of inflated ones. Final range 3–98%.
Explanations come from the strongest components: "4 ortak filmde %87 aynı fikirdesiniz", shared themes,
a shared director, common favourites.

**Discovery deck:** 18+ only, opt-in, excludes blocked users in both directions and people already swiped.
About 80% of the deck is the best matches and ~20% exploration, so the deck is not an echo chamber.

### 2.2 Synthetic benchmark — **not** a measure of real friendships

No public dataset records which strangers became good film friends, so we use a proxy built from real
MovieLens histories and **label it as synthetic**:

* Pick N = 300 held-out users and **retrain SVD without them** (no leakage through CF factors).
* Split each user's ratings into two pseudo-profiles ("taste twins"). For each A_i, rank all B_j by
  compatibility; the twin B_i should come first.
* **overlap**: each half gets an independent random 70% of the ratings (≈ 50% common films), with Gaussian
  noise (σ = 0.5★) on B's stars. Tests agreement plus taste.
* **disjoint**: a 50/50 partition with **no common films**. Only taste generalisation can find the twin, as
  when two like-minded people have watched different films.

**overlap** — twin mean score 98.0%, non-twin mean 45.3%

| Method | MRR | Hit@1 | Hit@5 | Hit@10 | Median rank |
|---|---|---|---|---|---|
| **CineMate compatibility (full)** | 0.960 | 0.923 | 1.000 | 1.000 | 1 |
| Rating agreement only | 0.328 | 0.120 | 0.563 | 0.823 | 5 |
| Taste vector only | 0.949 | 0.923 | 0.983 | 0.993 | 1 |
| CF vector only | 0.987 | 0.980 | 1.000 | 1.000 | 1 |
| Liked-film Jaccard only | 0.992 | 0.983 | 1.000 | 1.000 | 1 |
| Genre only | 0.811 | 0.733 | 0.900 | 0.950 | 1 |
| Random | 0.020 | 0.000 | 0.017 | 0.030 | 153 |

Non-twin pairs by number of co-rated films (score inflation check):

| Co-rated films | Pairs | Mean score | Std | Share ≥ 80% | Share ≤ 20% |
|---|---|---|---|---|---|
| 0 | 1563 | 32.7 | 14.4 | 0.0% | 25.3% |
| 1-2 | 4242 | 36.6 | 15.3 | 0.0% | 19.2% |
| 3-9 | 11475 | 43.1 | 17.6 | 0.7% | 12.5% |
| 10+ | 12620 | 51.8 | 19.5 | 5.5% | 7.8% |

**disjoint** — twin mean score 83.1%, non-twin mean 45.9%

| Method | MRR | Hit@1 | Hit@5 | Hit@10 | Median rank |
|---|---|---|---|---|---|
| **CineMate compatibility (full)** | 0.544 | 0.387 | 0.750 | 0.877 | 2 |
| Rating agreement only | 0.004 | 0.000 | 0.000 | 0.000 | 276 |
| Taste vector only | 0.601 | 0.490 | 0.733 | 0.807 | 2 |
| CF vector only | 0.419 | 0.283 | 0.567 | 0.687 | 4 |
| Liked-film Jaccard only | 0.004 | 0.000 | 0.000 | 0.000 | 267 |
| Genre only | 0.305 | 0.197 | 0.420 | 0.533 | 9 |
| Random | 0.018 | 0.003 | 0.010 | 0.020 | 148.5 |

Non-twin pairs by number of co-rated films (score inflation check):

| Co-rated films | Pairs | Mean score | Std | Share ≥ 80% | Share ≤ 20% |
|---|---|---|---|---|---|
| 0 | 3499 | 35.1 | 15.0 | 0.0% | 21.5% |
| 1-2 | 7480 | 41.1 | 16.0 | 0.1% | 14.2% |
| 3-9 | 13561 | 47.8 | 17.7 | 1.4% | 9.1% |
| 10+ | 5360 | 54.9 | 18.6 | 7.1% | 5.5% |

**Reading the results**

* **No single signal works in both situations.** Co-watch measures (liked Jaccard, CF) are near-perfect when
  the two people have rated the same films, but collapse to chance (MRR 0.004) when they have watched
  different films. The taste vector generalises but is weaker with overlap. The full score is within 3% of
  the best signal in *overlap* (MRR 0.960, Hit@5 = 100%) and within 10% of the best in *disjoint* (0.544;
  the twin is in the top 5 for 75% and the top 10 for 88% of 300 candidates). It is the only measure that is
  strong in both.
* **Rating agreement alone is a poor identifier** (MRR 0.33). That is expected: with σ = 0.5★ noise many
  strangers agree about as well as the twin on a few shared films. It is used as one signal, weighted by
  evidence, not as the score.
* **No inflated scores from little evidence.** Pairs with 0–2 co-rated films never reach 80% (0.0–0.1%) and
  average 33–41%. High scores require overlap *and* agreement, or strong taste similarity. The toy example
  of two identical ratings gives agreement 1.0, but its weight is shrunk to 2/(2+8) = 20% and the confidence
  factor pulls the final score toward 50%.
* An earlier version scored zero liked-overlap as evidence *against* a match. It had disjoint MRR 0.34 on a
  40-user smoke run; shrinking that component by co-watched count fixed it. Ranking now uses the unrounded
  score: the displayed whole-number percentage ties near the 98% cap.

**Caveat:** taste twins are the same person, so this measures whether the score can recognise *the same
taste* across different evidence. It does not measure whether strangers become friends. Weights were set by
design and sanity-checked here, not fitted to this proxy, to avoid overfitting a synthetic target.

### 2.3 Joint recommendations for a matched pair

Each person's personal scores are converted to percentiles over films **neither** has seen. The pair score
is `0.6·min(pA, pB) + 0.4·mean(pA, pB)`: *least misery* plus *average* aggregation (Masthoff 2004), so a
film one person would dislike cannot win just because the other loves it. Each item carries per-person fit
("Sen: %92 · Tuna: %88") and a reason for each side. The shared watchlist records what they pick.

---

## 3. Limitations and next steps

* **Popularity bias in evaluation:** offline accuracy rewards popular films. We report coverage, novelty and
  diversity next to it, and make explicit product choices (the cold cap, serendipity slots, explorer mode).
* **Catalogue:** 13,816 films with a tag genome (≤ 2019). Newer films need a text-only content path (the
  embedding model already supports it).
* **NL understanding** is rule-based plus embedding similarity. It handles the common Turkish and English
  patterns tested here, but unusual phrasing may only be matched semantically, without being turned into a
  hard filter. The UI shows the parsed intent as chips so the user can see what was understood.
* **Matching** is evaluated only on a synthetic proxy. Real success (conversations, matches that stick) should
  be measured from in-app signals once there are real users.
* **Feedback loop:** `rec_events` are logged but not yet used for training (planned: periodic retraining with
  in-app ratings and implicit signals).

### References

Cremonesi, Koren, Turrin (2010), *Performance of recommender algorithms on top-N recommendation tasks*. ·
Vig, Sen, Riedl (2012), *The Tag Genome*. · Carbonell & Goldstein (1998), *MMR*. ·
Herlocker et al. (1999), *An algorithmic framework for performing collaborative filtering*. ·
Masthoff (2004), *Group modeling: selecting a sequence of television items to suit a group of viewers*. ·
Harper & Konstan (2015), *The MovieLens Datasets*.
