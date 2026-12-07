# CineMate — Project plan

**Goal:** a free, locally runnable, full-stack platform that combines a film diary, natural-language
personalised film recommendations, and taste-based friend matching (friendship, not dating), with joint
recommendations, a shared watchlist and messaging for matched pairs.

**Constraints:** zero cost (no paid APIs, models, datasets or hosting; no credit card; no trials), local
open-source tooling, licence-checked data, real ML evaluated offline, security on, honest tests and docs.

## Phases

| # | Phase | Deliverables | Status |
|---|---|---|---|
| 0 | Research and decisions | Data sources and licences, stack, model choices | ✅ |
| 1 | Data engineering | MovieLens download (MD5), Wikidata/Wikipedia enrichment (resumable), cleaning, dedup, ID mapping, quality report, DB load, one-command pipeline | ✅ |
| 2 | Recommender | Content (tag genome PCA), PureSVD, popularity baselines; hybrid with cold-start blending; NL parser (TR/EN); multilingual semantic search; hard filters; MMR diversity; serendipity; explanations; offline evaluation | ✅ |
| 3 | Matching | Compatibility from rating agreement (shrunk), taste vectors, CF, liked overlap, genres, people, discovery appetite; confidence shrink; explanations; joint recommendations (least misery + average) | ✅ |
| 4 | Backend API | Auth (Argon2id, cookie JWT, CSRF header), diary, lists, stats, recommendations, discovery/swipe/match, messages + WebSocket, shared list, block/report, privacy, export, delete | ✅ |
| 5 | Frontend | Dark cinematic design system; 16 pages; responsive (mobile tab bar, touch swipe); accessible (keyboard stars, ARIA, skip link); loading/empty/error states | ✅ |
| 6 | Testing | pytest (unit, API, security, real-data), Vitest (unit/component), Playwright on local Edge (desktop + mobile) | ✅ |
| 7 | Evaluation reports | MODEL_REPORT.md (recommender + synthetic matching benchmark) | ✅ |
| 8 | Docs and hand-off | README, CLAUDE, ARCHITECTURE, DATA_SOURCES, API, TEST_REPORT, PROGRESS | ✅ |

## MVP scope (done) vs. next iterations

**MVP:** everything in the phases above, single-node, SQLite, local.

**Next (see PROGRESS.md → "Next steps"):**
1. Learn from in-app feedback: periodic retraining that folds CineMate users' own ratings into the SVD,
   and uses `rec_events` (opened, saved, dismissed) as implicit signal.
2. Text-only content path for films without a tag genome (newer films), using the existing multilingual
   embeddings, and catalogue growth beyond MovieLens.
3. Optional TMDB enricher (free key) for posters and overviews where the user provides a key.
4. Moderation tooling for reports (admin view).
5. PostgreSQL + Redis for multi-process deployment.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| MovieLens licence forbids commercial use and redistribution | Data never committed; documented; the code can retrain on the app's own ratings. |
| Wikimedia rate limits during enrichment | Polite client: back-off, `Retry-After`, resumable JSONL caches. |
| Thin profiles giving inflated match scores | Significance weighting plus confidence shrink toward 50%, checked with a synthetic benchmark. |
| An empty community for friend discovery on a fresh install | Optional, clearly labelled demo profiles from real anonymous MovieLens histories; removable. |
| Minors | Matching is 18+ only (server-enforced); discovery is opt-in; birth date never shown. |
