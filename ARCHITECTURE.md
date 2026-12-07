# Architecture

```
┌──────────────────────────── browser ────────────────────────────┐
│ React 19 SPA (Vite, TypeScript, react-router 7, custom CSS)     │
│  pages/ · components/ · lib/api.ts (fetch + CSRF header)        │
│  lib/realtime.tsx (WebSocket: new messages, typing, read)       │
└───────────────┬──────────────────────────────┬──────────────────┘
        REST /api (cookie session)      WS /ws (same cookie, Origin check)
┌───────────────┴──────────────────────────────┴──────────────────┐
│ FastAPI (uvicorn)                                               │
│  middleware: CORS · CSRF header · global rate limit · security  │
│              headers + CSP                                      │
│  routers: auth · users · movies · diary · recs · social ·       │
│           messages                                              │
│  deps: current_user · catalog · load_taste · blocked_ids        │
├─────────────────────────────┬───────────────────────────────────┤
│ SQLAlchemy 2 → SQLite (WAL) │ ML core (in-process, numpy)       │
│ users, user_movies, lists,  │ Catalog: content vectors,         │
│ swipes, matches, messages,  │ SVD factors, genome, text embeds, │
│ shared list, blocks,        │ inverted people indexes           │
│ reports, rec_events         │ recommender · query_parser ·      │
│                             │ matching                          │
└─────────────────────────────┴───────────────────────────────────┘
          ▲ load_db (upsert)              ▲ np.load / parquet
┌─────────┴───────────────────────────────┴───────────────────────┐
│ Offline pipeline (python -m cinemate.pipeline)                  │
│ movielens → enrich (Wikidata, Wikipedia) → build → evaluate →   │
│ train → embed → load_db                                         │
└─────────────────────────────────────────────────────────────────┘
```

## Why these choices

| Decision | Reason |
|---|---|
| **FastAPI + SQLAlchemy + SQLite** | Free, local, zero setup. SQLite in WAL mode handles a single-node app comfortably. The schema is plain SQLAlchemy, so switching to PostgreSQL is a `CINEMATE_DATABASE_URL` change. |
| **In-process numpy ML** instead of a vector DB or a model server | The catalogue is 13.8k films: scoring every film for a request is a few dense mat-vecs (≈ 10–60 ms). No extra service to run. |
| **PureSVD + tag genome + multilingual embeddings** instead of an LLM | Runs on a laptop CPU, needs no paid API, and is evaluated offline with real metrics (see MODEL_REPORT.md). The LLM-like part (understanding the request) is a rule-based TR/EN parser plus a small multilingual sentence encoder (ONNX via fastembed, no PyTorch). |
| **Cookie session JWT + CSRF header** | httpOnly cookie: JS cannot steal the token (XSS impact limited). SameSite=Lax plus a required custom header blocks CSRF without token plumbing. `token_version` gives "log out everywhere". |
| **React SPA served by FastAPI in production** | Single origin, so no CORS in production and the cookie stays first-party. Vite proxies in dev. |
| **Hand-written CSS design system** | No UI-kit dependency. Full control over the dark cinematic look; small bundle (~93 kB gzip JS). |

## Backend layout (`backend/cinemate`)

| Module | Responsibility |
|---|---|
| `config.py` | All settings, overridable by `CINEMATE_*` env vars. Secret key from env or generated once into `data/.secret_key`. |
| `db.py`, `models.py` | Engine (SQLite pragmas: WAL, foreign keys), ORM models. `UTCDateTime` keeps timestamps timezone-aware. |
| `security.py` | Argon2id hashing, JWT, input cleaning, sliding-window rate limiter. |
| `schemas.py` | Pydantic v2 request validation (lengths, enums, half-star ratings, age). |
| `deps.py` | Auth dependency, catalogue access, building a `UserTaste` from the diary, 18+ check, block lists. |
| `routers/*` | HTTP and WebSocket endpoints (see API_DOCUMENTATION.md). |
| `realtime.py` | In-process WebSocket hub (user → sockets). For several server processes, replace it with Redis pub/sub. |
| `etl/*` | Download, enrichment, cleaning, DB load. |
| `ml/catalog.py` | Loads all model artefacts once into an immutable `Catalog`; lazy multilingual embedder. |
| `ml/query_parser.py` | TR/EN natural-language request → `Intent` (genres ± negation, decades, years, runtime, language, themes, mood, "like X", obscure or popular). |
| `ml/recommender.py` | Personal scoring, hard filters, query relevance, blending, MMR diversity, serendipity, explanations, similar films, joint recommendations. |
| `ml/matching.py` | Taste profiles and the compatibility score with its components and explanations. |
| `ml/evaluate.py`, `ml/evaluate_matching.py` | Offline evaluation (recommender; synthetic matching benchmark). |
| `seed_demo.py` | Optional demo community from real anonymous MovieLens histories. |
| `e2e_server.py` | Isolated server (throw-away DB) for browser tests. |

## Request flow: "90lar suç filmi, korku olmasın"

1. `POST /api/recommendations` → rate limit → `current_user` → `load_taste(user)` (diary → catalogue indices).
2. `query_parser.parse` → genres `[Crime]`, exclude `[Horror]`, years 1990–1999.
3. `hard_mask`: catalogue ∧ filters ∧ not seen ∧ not "not interested".
4. `query_relevance`: semantic similarity (text embeddings) + projection onto genome tags + genre match.
5. `personal_scores`: SVD fold-in + content profile + popularity, blended by profile size (cold → warm),
   plus genre/people/language affinities and a dislike penalty.
6. Blend → MMR re-rank (λ = 0.8) → ~15% serendipity slots for lesser-known films → reasons per item.

## Friend matching flow

`GET /api/discover` builds (and caches per diary version) a `TasteProfile` for you and each
discoverable 18+ candidate who is not blocked or already swiped. It scores with `matching.compatibility`,
returns ~80% top matches plus ~20% exploration, and attaches reasons and common films.
`POST /discover/swipe` records the swipe. A reciprocal like creates a `Match` (`user_a < user_b`, unique),
pushes a `match` event over WebSocket, and unlocks messaging, joint recommendations and the shared watchlist.

## Security model (summary)

* Passwords: Argon2id. Login is timing-equalised with a dummy hash; the same error for unknown user or wrong password.
* Sessions: httpOnly SameSite=Lax cookie, `Secure` behind HTTPS; revocation by `token_version`.
* CSRF: custom `X-Requested-With` header required on unsafe methods; CORS allow-list only.
* XSS: React escapes all text; no `dangerouslySetInnerHTML`; strict CSP (`script-src 'self'`); input cleaned of control characters.
* SQL injection: ORM-bound parameters everywhere; `LIKE` wildcards escaped.
* Authorisation: every match, message and list query is scoped to the current user (`404`, not `403`, so existence does not leak).
* Abuse: per-IP and per-user rate limits, block (bidirectional invisibility, ends matches), report.
* Privacy: discovery opt-in and 18+ only; private profile; hidden history; e-mail and birth date never exposed; JSON export; hard account deletion.
* WebSocket: cookie auth plus an `Origin` allow-list (protects against cross-site WebSocket hijacking).

## Scaling notes

The single-process design is deliberate for a free local app. To scale out: PostgreSQL; Redis for the
rate limiter, the WebSocket hub and the profile cache; precomputed candidate profiles for discovery
(nightly); and the ML core behind its own worker if the catalogue grows past ~10⁵ films (then an ANN index).
