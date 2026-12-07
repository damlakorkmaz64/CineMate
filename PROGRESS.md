# Progress log

Updated after each phase. Newest first.

## 2026-12-07 — Phase 9: public deployment preparation

**Done**
* Production mode (`CINEMATE_ENV=production`): it refuses a weak secret and turns on Secure cookies and HSTS.
  Client IPs are proxy-aware and spoof-resistant (platform header, trusted hops). PostgreSQL support:
  psycopg 3, URL normalisation, portable genre filter and sorts.
* **No-signup guest demo** (`POST /api/auth/guest`):
  - a sandboxed account that sees and matches only the labelled demo profiles;
  - invisible to real users, with no password and no re-login;
  - purged after 24 h; rate-limited and capped.
* **Licences:** public builds show only posters that are verifiably free on Wikimedia Commons (605), each with
  its credit. Footer credits for MovieLens, Wikidata and Wikipedia. MovieLens is never redistributed: a private,
  SHA-256-verified artefact archive (`cinemate.deploy.pack`) is fetched at runtime with a read-only token.
* **Memory:** the multilingual encoder is rebuilt as a slim ONNX graph, a memory-mapped fp16 word table and a
  SentencePiece tokenizer. It is reproducible from pinned public revisions with checksums, and its output is
  identical. Argon2 runs are capped per process; heavy imports are lazy.
* **Vercel:**
  - `vercel.json`, `api/index.py` and a root `requirements.txt`;
  - lazy, retrying cold-start bootstrap with a Postgres advisory lock;
  - chat and unread-count polling as a fallback for WebSockets.
* `Dockerfile` with the same eager bootstrap, as an alternative container profile.
* Tests: pytest 85, Vitest 17, E2E 14 (new guest scenario). A production smoke test ran in a clean virtual
  environment against local PostgreSQL. Docs: DEPLOYMENT.md, PORTFOLIO.md, README.

**Open**
* First live deployment and its verification; screenshots for PORTFOLIO.md.
* Under 12 concurrent requests a single process peaked at ~1.1 GB RSS locally (cause not yet found). It does
  not matter on Vercel (2 GB per instance) but would on a 512 MB container host.
* Rate limits and the WebSocket hub are per instance on serverless (documented in DEPLOYMENT.md).

## 2026-12-07 — Phases 6–8: tests, evaluation reports, documentation

**Done**
* Full enrichment finished (Wikidata + Wikipedia for 13,816 films): overview 98.5%, poster 97.6%,
  runtime 95.3%, director 98.9%. Data rebuilt, models retrained, multilingual embeddings built, DB reloaded.
* Recommender evaluation re-run with a wider weight grid: warm hybrid NDCG@10 **0.1395** (popularity
  baseline 0.0737, PureSVD 0.1334). Cold-start popularity weight capped by product rule (documented): 87% of
  popularity's NDCG with 52× coverage.
* New **synthetic matching benchmark** (`ml/evaluate_matching.py`, taste-twin splits, SVD retrained without
  the evaluated users). It found and fixed a bias: like-minded users with different watched films were
  penalised by the liked-overlap component (disjoint-split MRR 0.34 → 0.73 on a 40-user smoke run).
* Matching benchmark (300 users): full score MRR 0.960 (overlap) / 0.544 (disjoint, no common films), where
  co-watch measures fall to chance (0.004). Pairs with 0–2 common films never score ≥ 80%.
* Natural-language quality pass on real requests: fixed parser tags missing from the genome, soft-AND of
  requested concepts, mood averaging, and a hidden-gems definition (details in MODEL_REPORT.md §1.2–1.3).
* Frontend tests: Vitest (17) and Playwright E2E on local Edge, desktop and mobile (12). Real-data pytest
  suite (12) added. All suites green: pytest 61, Vitest 17, E2E 12; see TEST_REPORT.md.
* CSP fix: 4% of posters come from `thumb.wikimedia.org` and were blocked.
* Bugs found and fixed by tests: onboarding 500 (rated + favourite), timezone-less timestamps, star widget
  0.5★ vs. API 1–5, keyboard clear at 5★, rating race on the film page, missing accessible name on the
  mobile "Öner" button, English genre names in demo bios, Turkish grammar in joint reasons.
* `CINEMATE_SHOW_POSTERS` switch (posters are Wikimedia fair-use hotlinks; turn off for public deployment).
* `requirements.txt` and `requirements-dev.txt` added (pinned).
* Docs written: README, CLAUDE, PROJECT_PLAN, ARCHITECTURE, DATA_SOURCES, MODEL_REPORT, API_DOCUMENTATION,
  TEST_REPORT, PROGRESS.

## 2026-12-07 — Phase 5: frontend

* React 19 + Vite 6 SPA, all 16 pages, dark cinematic design system, mobile tab bar, touch and keyboard
  swipe deck, WebSocket chat with typing and read receipts, loading, empty and error states throughout.
* Manual browser walk-through: register → onboarding → home → NL recommendations → friend deck → match →
  joint recommendations → messages → settings, on desktop and mobile.

## 2026-12-06 — Phases 3–4: matching and API

* Compatibility score (agreement with significance weighting, taste and CF vectors, genres, people,
  discovery) with a confidence shrink; joint recommendations (least misery + average).
* FastAPI backend: auth, diary, lists, stats, recommendations, discovery, matches, messaging + WebSocket,
  shared watchlist, block/report, privacy, export and delete; security middleware. 49 tests.
* Optional demo community from real anonymous MovieLens histories (badged, removable).

## 2026-12-06 — Phases 1–2: data and recommender

* Reproducible, resumable ETL: MovieLens 25M (MD5-verified), Wikidata SPARQL, Wikipedia API, cleaning,
  dedup, ID mapping, quality report.
* Content (genome PCA), PureSVD, baselines; hybrid tuned on validation users; NL parser (TR/EN); semantic
  search; MMR; serendipity; explanations; strong-generalisation evaluation.

## Next steps

1. **Use in-app feedback:** periodic retraining that adds CineMate users' ratings to the SVD and uses
   `rec_events` (opened, saved, dismissed) as implicit signal; an A/B switch for blend weights.
2. **Newer films:** a text-only content path (embeddings of the Wikipedia overview) for films without a tag
   genome, and catalogue growth via Wikidata.
3. Optional TMDB enricher when the user supplies a free key (more posters, plots).
4. Moderation view for reports; e-mail verification (needs an SMTP server, so it stays optional).
5. Measure real matching quality from in-app signals (mutual likes, conversations) instead of the synthetic proxy.
6. Shared state for multi-instance hosting: a free Redis-compatible store or Postgres LISTEN/NOTIFY for the rate limiter and WebSocket fan-out.
