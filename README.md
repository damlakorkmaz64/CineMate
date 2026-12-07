# CineMate 🎬

**Film diary + natural-language personal recommendations + taste-based friend matching.**
Write *"Interstellar gibi ama daha az bilinen, 2 saatten kısa"* and get films you haven't seen, each with
the reason it was picked. Find people whose ratings genuinely agree with yours, match when you both
like each other, and get "what should we watch together" picks that are fair to both of you.

Everything runs **locally and for free**: no paid APIs, no API keys, no credit card, no LLM subscription.
The data comes from MovieLens 25M, Wikidata and Wikipedia. The recommender and matching are real,
offline-evaluated ML (see [MODEL_REPORT.md](MODEL_REPORT.md)).

| | |
|---|---|
| Film diary | Watched, 1–5★ with half stars, favourites, watchlist, reviews, custom lists, stats |
| Recommendations | Turkish/English natural language, hard filters (genre, year, runtime, language, rating), "like X", mood, hidden gems, cold start, diversity, explanations |
| Friend matching | Opt-in, 18+ only; swipe cards with compatibility %, why you match, common films; mutual like → match |
| Together | Joint recommendations unseen by both, shared watchlist, real-time messaging with film sharing |
| Safety | Argon2id, httpOnly cookie sessions, CSRF protection, rate limits, CSP, block/report, private profile, hidden history, data export, account deletion |

## Quick start (Windows, PowerShell)

Requirements: **Python 3.12**, **Node.js 20+**, ~6 GB free disk (about 1.5 GB of it stays used after
the pipeline), an internet connection for the one-time data download.

```powershell
cd CineMate
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements-dev.txt
```

Build the data and models with one command. It downloads ~250 MB from GroupLens and enriches the films
from Wikidata/Wikipedia. The first run takes about 1–2 hours, mostly polite Wikipedia requests; it is
resumable, so if interrupted just run it again:

```powershell
cd backend
..\.venv\Scripts\python -m cinemate.pipeline
```

Optional: add a demo community so friend discovery isn't empty on a fresh install (profiles built from
real anonymous MovieLens raters, clearly badged "Demo", removable with `--remove`):

```powershell
..\.venv\Scripts\python -m cinemate.seed_demo -n 300
```

Build the web app and start the server:

```powershell
cd ..\frontend
npm install
npm run build
cd ..\backend
..\.venv\Scripts\python -m uvicorn cinemate.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**, create an account and rate a few films. That's it.

### Development mode

```powershell
# terminal 1 (backend/)
..\.venv\Scripts\python -m uvicorn cinemate.main:app --reload --port 8000
# terminal 2 (frontend/)
npm run dev        # http://localhost:5173, proxies /api and /ws
```

macOS/Linux: use `python3.12 -m venv .venv` and `.venv/bin/python`; everything else is the same.

## Tests

```powershell
cd backend;  ..\.venv\Scripts\python -m pytest -q          # unit, API, security, real-data (if built)
cd frontend; npm test                                       # Vitest
cd frontend; npm run e2e                                    # Playwright on local Microsoft Edge, desktop + mobile
```

Results and coverage: [TEST_REPORT.md](TEST_REPORT.md).

## Configuration

All optional, via environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `CINEMATE_DATA_DIR` | `./data` | Where data, models and the SQLite DB live |
| `CINEMATE_DATABASE_URL` | SQLite in data dir | Any SQLAlchemy URL (e.g. PostgreSQL) |
| `CINEMATE_SECRET_KEY` | generated once into `data/.secret_key` | JWT signing key |
| `CINEMATE_COOKIE_SECURE` | `0` | Set `1` when served over HTTPS |
| `CINEMATE_CORS_ORIGINS` | `http://localhost:5173,…` | Allowed browser origins |
| `CINEMATE_SHOW_POSTERS` | `1` | Set `0` for public deployments (see DATA_SOURCES.md, "Posters") |
| `CINEMATE_DEMO_AUTO_LIKE` | `1` | Demo profiles like you back when compatibility ≥ 55% |
| `CINEMATE_TOKEN_MINUTES` | `10080` | Session length |

## Documentation

* [ARCHITECTURE.md](ARCHITECTURE.md): system design, module map, security model
* [DATA_SOURCES.md](DATA_SOURCES.md): sources, licences, ETL, data quality
* [MODEL_REPORT.md](MODEL_REPORT.md): recommender and matching methods, offline evaluation
* [API_DOCUMENTATION.md](API_DOCUMENTATION.md): REST and WebSocket API (live docs at `/api/docs`)
* [TEST_REPORT.md](TEST_REPORT.md): what is tested and the latest results
* [PROJECT_PLAN.md](PROJECT_PLAN.md) · [PROGRESS.md](PROGRESS.md) · [CLAUDE.md](CLAUDE.md)

## Licences and credits

Code: yours to license. Data: **MovieLens 25M** © GroupLens Research, for non-commercial and research use
(Harper & Konstan, 2015); **Wikidata** (CC0); **Wikipedia** text (CC BY-SA 4.0, linked on every film page).
Embedding model: paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0). Fonts: Fraunces and Inter (OFL).
See [DATA_SOURCES.md](DATA_SOURCES.md) before deploying publicly.
