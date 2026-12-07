# Data sources, licences and pipeline

CineMate uses **only free sources that need no account, no API key and no credit card**. Everything is
downloaded and processed by one reproducible command, so the user never has to find, download or
clean data manually:

```powershell
.venv\Scripts\python -m cinemate.pipeline          # run from backend/
```

Raw and processed data live in `data/` and are **never committed** (`.gitignore`): some of the licences
below forbid redistribution.

## Sources

| Source | What we use | Licence / terms | Access |
|---|---|---|---|
| **MovieLens 25M** (GroupLens, University of Minnesota) | 25,000,095 ratings by 162,541 anonymous users on 62,423 films; the **Tag Genome** (1,128 tag relevance scores for 13,816 films); user tags; IMDb/TMDB id links | GroupLens usage licence: free for research and non-commercial use. No redistribution without permission. Must cite the dataset. No endorsement implied. | `https://files.grouplens.org/datasets/movielens/ml-25m.zip` (≈ 250 MB, MD5-verified, no key) |
| **Wikidata** | Original title, runtime (P2047), original language (P364), country (P495), director (P57), cast (P161 ∪ voice actors P725, ordered by notability), English Wikipedia article | **CC0 1.0** (public domain) | Public SPARQL endpoint `query.wikidata.org`, keyless. Polite: descriptive User-Agent, 3 parallel workers, retries with back-off. |
| **English Wikipedia** | Plot summary (lead section extract), main page image (poster) URL, article link | Text: **CC BY-SA 4.0**. Shown with attribution and a link to the article on the film page. Images: per-file licence (see "Posters"). | MediaWiki Action API (`prop=extracts\|pageimages`), keyless, 20 titles per request, honours `Retry-After` on HTTP 429. |
| **TMDB** (optional, not required) | Could provide posters and overviews for more films | Free API key; TMDB terms require attribution | **Not used by default.** `TMDB_API_KEY` is reserved in config for a future optional enricher; the app is fully functional without it. |
| **paraphrase-multilingual-MiniLM-L12-v2** (sentence-transformers, via fastembed ONNX) | Multilingual (TR/EN) sentence embeddings for semantic search | **Apache-2.0** | Downloaded once (~0.22 GB) from Hugging Face by `fastembed`, no account; runs locally on CPU. |
| Fraunces, Inter (via Fontsource) | UI fonts | SIL **OFL 1.1** | npm packages, self-hosted (no Google Fonts requests). |

Citation required by GroupLens:

> F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context.
> ACM Transactions on Interactive Intelligent Systems 5, 4: 19:1–19:19. https://doi.org/10.1145/2827872

### What this means for deployment

* **Local / personal / research use** (the default): all sources are fine as used.
* **Public or commercial deployment:** MovieLens ratings and the tag genome may **not** be used
  commercially without permission from GroupLens. You would need to request permission or retrain on your
  own users' ratings (the code supports this: models are trained from `ratings_train.parquet`, and user
  diaries are stored in the app DB). Set `CINEMATE_SHOW_POSTERS=0` (see below).

### Posters

Most film posters on English Wikipedia are **non-free files used under fair use** on Wikipedia itself.
CineMate does **not download or store** them. It only stores the URL and lets the browser load the
image from `upload.wikimedia.org` (hotlink, `referrerpolicy=no-referrer`); the film page links to the
Wikipedia article. This is reasonable for a local, personal app, but fair use on Wikipedia does not
automatically extend to third-party sites. For any public deployment set **`CINEMATE_SHOW_POSTERS=0`**:
the UI then shows generated typographic covers, which it already uses for films without an image.

### Personal data

The demo community (`python -m cinemate.seed_demo`) is built from **anonymous** MovieLens raters'
real rating histories. MovieLens users have no names, ages or text. Display names, handles and ages are
generated, and the profiles are flagged `is_demo` and badged "Demo" in the UI. They cannot log in and
never send messages or write reviews. Remove them with `python -m cinemate.seed_demo --remove`.

## Pipeline (ETL)

`cinemate/pipeline.py` runs these steps; each is also runnable on its own (`python -m cinemate.etl.<step>`):

1. **`etl.movielens`**: downloads `ml-25m.zip`, verifies the MD5 published by GroupLens, extracts only the
   needed CSVs, then deletes the zip (saves ~250 MB).
2. **`etl.enrich`**: for catalogue films (those with a tag genome), joins on IMDb id to Wikidata
   (batches of 100), then fetches Wikipedia extracts and images for the linked articles (batches of 20).
   Results are cached as JSONL (`data/raw/wikidata.jsonl`, `wikipedia.jsonl`), so the step is
   **resumable**: an interrupted run continues where it stopped, and re-runs only fetch what is
   missing. Partial or truncated lines are tolerated. Failed batches are split and retried.
3. **`etl.build`** cleans, deduplicates and maps IDs:
   * Titles: strips the year, moves trailing articles back ("Matrix, The" → "The Matrix"), and removes "a.k.a." suffixes.
   * IDs: `movieId` ↔ `imdbId` (`tt` + 7 digits) ↔ `tmdbId` ↔ Wikidata QID. Films with a missing or
     duplicate IMDb id are dropped from the catalogue (0 in 25M).
   * Ratings: restricted to catalogue films; `item` is a dense 0..n-1 index used by every model matrix.
   * Aggregates: rating count, mean, **Bayesian average** (prior m = 50 ratings at the global mean),
     popularity percentile.
   * Themes: genome tags with relevance ≥ 0.5, minus non-descriptive ones (`author:…`, "afi 100", "imdb top 250", "oscar …", "criterion", bare years).
     Keywords: user tags applied ≥ 3 times.
   * Outputs: `movies.parquet`, `ratings_train.parquet`, `genome.npy` (float16), `genome_tags.json`,
     and **`data_quality.json`** (counts and missing rate per field).
4. **`ml.train`**: content vectors (PCA-64 of the genome) and PureSVD item factors (k = 64).
5. **`ml.embed`**: multilingual text embeddings for every film and every genome tag.
6. **`ml.evaluate`** (optional, `--skip-eval`): offline recommender evaluation → `data/models/eval_results.json`,
   which also stores the tuned hybrid weights that the production recommender reads.
7. **`etl.load_db`**: upserts films into the app database (SQLite) with an accent-folded search column.

### Updating

* `python -m cinemate.pipeline --refresh` drops cached enrichment records that came back empty and fetches
  them again (Wikidata and Wikipedia are edited continuously). Then it rebuilds and retrains.
* When GroupLens publishes a newer dataset, change the URL and MD5 in `etl/movielens.py`. Every later step is
  data-driven.
* `load_db` is an upsert, so user diaries, lists and matches survive catalogue updates (films are keyed
  on the MovieLens `movieId`).

## Data quality

Numbers from `data/processed/data_quality.json` after the full pipeline (see that file for the latest run):

| Item | Value |
|---|---|
| Raw MovieLens | 62,423 films · 25,000,095 ratings · 162,541 users |
| Catalogue (films with tag genome) | 13,816 films · 24,674,113 ratings used |
| Dropped (missing/duplicate IMDb id) | 0 |

| Field | Coverage | Missing |
|---|---|---|
| Year | 99.9% | 0.1% |
| Genres | 99.7% | 0.3% |
| Overview (Wikipedia) | 98.5% | 1.5% |
| Runtime (Wikidata) | 95.3% | 4.7% |
| Original language | 98.5% | 1.5% |
| Country | 99.4% | 0.7% |
| Director(s) | 98.9% | 1.1% |
| Cast | 95.7% | 4.3% |
| Poster image URL | 97.6% | 2.4% |
| Community keywords (≥3 uses) | 56.0% | 44.0% |
| Themes (tag genome) | 100.0% | 0.0% |

Known limitations:

* The catalogue is the **13,816 films that have a tag genome** (MovieLens 25M, films up to 2019). Newer films
  are not included: the content model needs genome vectors. Extending this would require a text-only
  content path (the embedding model already supports it) and is listed in PROGRESS.md.
* Wikidata or Wikipedia coverage is lower for older and non-English films, so runtime, cast or overview can be
  missing. The recommender treats a missing runtime as "unknown": a film with no runtime is excluded
  when you set a runtime filter, so the filter is never violated.
* MovieLens includes some TV miniseries and documentary series. Wikidata sometimes gives their per-episode
  runtime (e.g. *Taken*, 2002: 88 min), so a runtime filter cannot always tell them apart from films. Works
  over 200 minutes and entries without a year are softly demoted in recommendations.
