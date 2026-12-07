# Test report

Last full run: **2026-12-07** on Windows 11, Python 3.12, Node 20.18, Microsoft Edge (Playwright `msedge` channel).

| Suite | Command | Result |
|---|---|---|
| Backend unit + API + security (synthetic fixtures) | `pytest -q` in `backend/` | ✅ 73 passed (an earlier version of this suite also passed on PostgreSQL 17 via `CINEMATE_TEST_DATABASE_URL`) |
| Backend real-data tests (`-m real`, MovieLens + enrichment) | `pytest -q -m real` | ✅ 12 passed |
| Frontend unit + component (Vitest, jsdom) | `npm test` | ✅ 17 passed |
| Browser E2E (Playwright, desktop 1360×860 + mobile 390×844 touch) | `npm run e2e` | ✅ 14 passed (7 scenarios × 2 viewports) |
| Type check + production build | `npm run build` | ✅ |
| Dependency audit (runtime) | `npm audit --omit=dev` | 0 vulnerabilities |
| Recommender offline evaluation | `python -m cinemate.ml.evaluate` | see MODEL_REPORT.md |
| Matching synthetic benchmark | `python -m cinemate.ml.evaluate_matching` | see MODEL_REPORT.md |

No test is skipped or marked expected-to-fail. The two pytest warnings come from a third-party
deprecation (Starlette's TestClient on httpx), not from CineMate code.

## What is covered

### Backend (`backend/tests`)

| File | Tests | Covers |
|---|---|---|
| `test_query_parser.py` | 6 | TR/EN parsing: genres and negation ("korku olmasın"), decades and year ranges, runtime ("2 saatten kısa"), language suffixes ("Korece"), references ("Interstellar gibi", quoted titles), mood ("bugün üzgünüm, moralimi yükselt"), the five example requests from the spec, and plain text that must not invent constraints; Turkish accent folding. |
| `test_recommender.py` | 13 | Hard filters and parsed query constraints are never violated; watched and "not interested" excluded; cold start works with zero ratings; the request overrides history; reference films excluded; reasons on every item; MMR reduces near-duplicates (adversarial fixture); hidden gems; joint recommendations exclude films either person has seen and are fair to both (least misery). |
| `test_matching.py` | 6 | Similar taste beats opposite taste; rating agreement uses stars, not co-watching (same films and opposite ratings → no match); sparse profiles are not over-confident; significance weighting; symmetry and score bounds; explanations. |
| `test_security.py` | 6 | Argon2 hashing and verification, marker hashes that can never verify, the Argon2 concurrency cap, JWT round-trip and tampering, input cleaning, rate limiter window. |
| `test_guest.py` | 6 | No-signup demo: guests see and swipe only demo profiles, real users never see guests (deck, profiles, public reviews), guests cannot log in or change a password, can delete themselves; guest creation is rate-limited; expired guests are purged with all their data. |
| `test_deploy.py` | 16 | Client IP behind a trusted proxy and via the platform header, spoofing ignored; Postgres URL normalisation; Postgres-portable genre filter and NULLS LAST sorts; poster modes (incl. NaN URLs) and Commons file names; production refuses a weak secret; artefact bootstrap download, SHA-256 check, path-traversal rejection, GitHub URL mapping; lazy cold start runs once, retries after a failure, and answers 503 only on `/api`. |
| `test_api.py` | 20 | Register, login, logout and `/me`; validation messages; login rate limit; unauthenticated access; **CSRF header required**; tampered cookie; security headers and CSP; **SQL injection inert** in search; movie detail and similar; diary, lists, onboarding (plus a regression test for the duplicate rated+favourite 500); recommendations; **under-18 cannot use discovery**; discovery opt-in; full match → message → WebSocket push → read receipts → joint recommendations → shared list → unmatch closes messaging; non-participants get 404; **WebSocket rejects foreign Origin and anonymous**; demo auto-like; **private profile and hidden history**; export and hard delete; logout-all revokes old tokens; timestamps are timezone-aware. |
| `test_real.py` | 12 | On the real catalogue: every poster host is allowed by the CSP; every parser tag exists in the genome; "güçlü kadın karakterli" returns female-led films; "karanlık atmosferli, güçlü kadın karakterli" satisfies both concepts; "bugün üzgünüm, beni neşelendir" returns feel-good, not dark, films; shape; films similar to Interstellar are mostly sci-fi; "90lar suç filmi, korku olmasın" returns only 1990s Crime without Horror, each with reasons; "2 saatten kısa" never returns a film over 120 min or with unknown runtime; "Interstellar gibi ama daha az bilinen" excludes watched and reference films and is less popular than the reference; horror-lover vs family-lover recommendations differ; a horror fan matches another horror fan ≥ 15 points higher than a family-film fan. |

### Frontend (`frontend/src/**/*.test.ts(x)`)

| File | Covers |
|---|---|
| `lib/lib.test.ts` | Swipe decision (distance, flick velocity, narrow cards, jitter ignored), rotation and stamp clamping; genre and runtime formatting; `timeAgo` with offset-aware UTC; API client sends the CSRF header and JSON, surfaces server messages, maps 429; query-string builder. |
| `components/ui.test.tsx` | Star rating is a keyboard-operable slider (half steps, bounds, minimum 1, back to 0); read-only mode; poster falls back to a generated cover on image error with `no-referrer`; **XSS:** markup in titles and reasons renders as text. |

### E2E (`frontend/e2e/app.spec.ts`, each runs on desktop and on mobile)

1. Private pages redirect to login; wrong credentials show an error.
2. Register → onboarding (genre chips, discovery mode, rating films **with the keyboard**) → personalised home.
3. Natural-language request → intent chips → results within 1990–1999, without Horror, each with reasons.
4. Friend discovery: opt-in screen → swipe → mutual like with a demo profile → match dialog → message; a
   message containing `<img onerror>` is shown as text and does not execute.
5. Rate a film from its page → it appears in the diary.
6. Responsive layout: tab bar on mobile, top navigation on desktop, no horizontal overflow.

E2E runs against an isolated server (`cinemate.e2e_server`, throw-away `data/e2e.db`, real catalogue,
80 demo profiles). It never touches the user's database.

## Bugs found by testing and fixed

| Found by | Bug | Fix |
|---|---|---|
| Browser E2E (manual) | Onboarding returned 500 when a film was both rated and favourited (pending row hidden by `autoflush=False`, UNIQUE violation) | `db.flush()` in `_get_or_create`; distinct counting; regression test |
| Browser E2E (manual) | Message list showed "3 hours ago" for a message just sent (SQLite dropped tzinfo, client read UTC as local time) | `UTCDateTime` column type; regression test |
| Vitest | At 5★ the right-arrow key cleared the rating (the click "toggle off" logic ran on keyboard input) | Keyboard sets values directly |
| Playwright | The star widget allowed 0.5★, which the API rejects (1–5); the first key press failed with 422 and later presses were lost | Minimum non-zero rating is 1 in the widget; unit and E2E tests |
| Playwright | Rapid rating changes on the film page could be reverted by slower responses; rating before the session loaded showed "log in first" | Optimistic update with latest-request-wins; stars read-only until auth resolves |
| Playwright | The mobile "Öner" button had no accessible name (icon only) | `aria-label` |
| Real-data review | The parser mapped five phrases to genome tags that do not exist (e.g. "strong female lead"), so they were silently ignored | Corrected vocabulary; a test checks every parser tag exists |
| Real-data review | Multi-concept requests behaved like OR ("dark" swamped "strong female lead"); "cheer me up" surfaced dark comedies via "funny" | Concept groups with soft-AND; mood tags averaged; regression tests |
| Real-data review | "Lesser-known" results were mostly TV miniseries and films with very few ratings | Hidden-gem definition (outside the top 15%, ≥ 50 ratings, quality boost); long-form and no-year demotion |
| Real-data review (browser console) | 590 posters (4%) are served from `thumb.wikimedia.org`, which the CSP blocked | Host added to `img-src`; a test checks every poster host against the CSP |
| Matching benchmark | Rounded scores tied at the 98% cap, so ranking among top candidates was arbitrary | Ranking uses the unrounded score |
| Matching benchmark | Friends with the same taste but different watched films were penalised by the liked-overlap component (MRR 0.34) | Liked-overlap weight shrunk by co-watched count (MRR 0.73) |
| Real-data review | Demo bios used English genre names; joint-recommendation reasons used third person for "you" | Turkish genre names; second-person grammar |

## Not covered / limitations

* No load or performance testing beyond observing ~10–60 ms recommendation latency locally.
* Screen-reader testing was not done with a real screen reader; accessibility is checked through roles,
  labels and keyboard operation in tests.
* E2E runs on Chromium (Edge) only; Firefox and WebKit were not tested (no browser download).
