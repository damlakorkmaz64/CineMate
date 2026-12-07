# CLAUDE.md — working notes for AI assistants on CineMate

## Non-negotiable project rules

* **Zero cost:** no paid APIs, services, datasets, models, hosting or libraries; nothing that needs a
  credit card or a time-limited trial. Prefer local, open-source tools. No paid LLM APIs.
* **Real product, not a demo:** no fake data presented as real. Demo profiles are flagged `is_demo`
  and built only from anonymous MovieLens rating histories, with no fabricated reviews or messages.
* **Licences:** check terms before adding any source. Never commit `data/`. No scraping against a site's terms.
* **Security stays on:** never disable TLS verification, CSRF, rate limits, CSP or auth checks to make
  something pass. (On Windows the system store lacks a root that Wikimedia uses: use `requests` + `certifi`.)
* **Tests must be honest:** run them; never skip or weaken a failing test to make it green.
* Keep `PROGRESS.md` and the other docs current after each phase.

## Commands

```powershell
# backend (run from backend/)
..\.venv\Scripts\python -m pytest -q                     # unit + API + security tests
..\.venv\Scripts\python -m pytest -q -m real             # tests on the real catalogue (needs data/)
..\.venv\Scripts\python -m cinemate.pipeline             # full ETL + training (idempotent, resumable)
..\.venv\Scripts\python -m cinemate.ml.evaluate          # recommender offline evaluation
..\.venv\Scripts\python -m cinemate.ml.evaluate_matching # synthetic matching benchmark
..\.venv\Scripts\python -m uvicorn cinemate.main:app --port 8000

# frontend (run from frontend/)
npm run dev          # Vite on :5173, proxies /api and /ws to :8000
npm test             # Vitest unit/component tests
npm run build        # type-check + production build (served by FastAPI from frontend/dist)
npm run e2e          # Playwright on local Microsoft Edge; starts an isolated server (data/e2e.db)
```

## Gotchas

* Shell: Windows. Write Python files with an editor tool, not shell heredocs: `\b` in a regex has been
  turned into a backspace character before.
* Use `node node_modules/vite/bin/vite.js` in launch configs; `npm` can resolve to WSL bash.
* Vite is pinned to 6.x: Vite 7+/rolldown native bindings fail on Node 20.18.
* SQLAlchemy sessions use `autoflush=False`. Call `db.flush()` after `db.add()` if a later query in the
  same request must see the row (see `diary._get_or_create`).
* SQLite drops tzinfo: always use `models.UTCDateTime` for timestamp columns.
* Model artefacts are loaded once at startup (`ml.catalog.get_catalog`). Restart the API after retraining.
* `match` percentages in recommendations are within-pool percentiles, not probabilities. Compatibility
  scores are shrunk toward 50 when evidence is thin. Keep it that way.
* All user-facing strings are Turkish. Code, comments and docs are English.

## Where things are

See ARCHITECTURE.md (module map), API_DOCUMENTATION.md, DATA_SOURCES.md, MODEL_REPORT.md and TEST_REPORT.md.
