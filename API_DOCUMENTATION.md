# CineMate API

Base URL: `http://127.0.0.1:8000/api` (in dev the Vite server proxies `/api` and `/ws`).
Interactive OpenAPI docs: **`/api/docs`** (Swagger UI), schema at `/api/openapi.json`. That
schema is generated from the code and is always the authoritative reference; this page explains the
conventions and the non-obvious behaviour.

## Conventions

| Topic | Rule |
|---|---|
| Format | JSON in, JSON out. Dates `YYYY-MM-DD`; timestamps ISO-8601 **with UTC offset** (`+00:00`). |
| Auth | Session JWT (HS256) in the `cinemate_session` cookie: `httpOnly`, `SameSite=Lax`, `Secure` when `CINEMATE_COOKIE_SECURE=1`, 7-day lifetime. `Authorization: Bearer <token>` is also accepted for non-browser clients. |
| CSRF | Every state-changing request (`POST/PUT/PATCH/DELETE` under `/api`) **must** send `X-Requested-With: cinemate`. Browsers cannot add a custom header cross-site without a CORS preflight, which the API refuses for unknown origins. Missing header → `403`. |
| Errors | `{"detail": "<Turkish, user-facing message>"}`. Validation errors → `422` with a readable Turkish `detail`. |
| Rate limits | Per IP, sliding window, `429` with `Retry-After`. Global: 600 req/min. Login 10/5 min, register 10/10 min, recommendations 60/min, feedback 240/min, swipe 120/min, send message 30/min, reports 10/hour. |
| Privacy | E-mail and birth date are **never** returned for anyone but yourself. Blocked users are invisible to each other everywhere (discover, matches, messages, profiles). |

## Auth — `/api/auth`

| Method | Path | Body | Notes |
|---|---|---|---|
| POST | `/register` | `{email, username, password, display_name, birth_date}` | Password ≥ 8 chars, at least one letter and one digit; username `[a-zA-Z0-9_.]{3,30}`; minimum age 13. Sets the session cookie. `409` if e-mail/username is taken. |
| POST | `/login` | `{login, password}` | `login` is e-mail or username. Same timing and the same `401` message for unknown user and wrong password (no user enumeration). |
| POST | `/logout` | – | Clears the cookie. |
| POST | `/logout-all` | – | Increments `token_version`: every issued token (all devices) becomes invalid. |
| GET | `/me` | – | Your own account (`MeOut`), including `can_match` (18+ check). |

## Account and privacy — `/api/me`, `/api/users`

| Method | Path | Notes |
|---|---|---|
| PATCH | `/me/profile` | `{display_name?, bio?, avatar?, fav_genres?, languages?, discovery_mode?}`. Text is cleaned of control characters. |
| PATCH | `/me/privacy` | `{discover_enabled?, profile_private?, hide_history?}`. Turning on discovery for an under-18 account → `403`. Discovery is **off by default**. |
| POST | `/me/password` | `{current_password, new_password}`. Signs out all other sessions (the current one gets a fresh cookie). |
| GET | `/me/export` | Your full data as JSON (profile, diary, lists, matches, messages you sent). |
| DELETE | `/me` | `{password}`. **Hard delete** of the account and all personal rows (diary, lists, swipes, matches, messages, reports you filed). |
| GET | `/users/{username}` | Public profile. A private profile shows only to matches. Demo profiles carry `is_demo: true`. |
| GET | `/users/{username}/diary` | Public diary. Empty if `hide_history` is set or the profile is private and you are not matched. |

## Movies — `/api/movies`

| Method | Path | Notes |
|---|---|---|
| GET | `/search?q=&genre=&year_min=&year_max=&sort=relevance\|popular\|rating\|newest\|oldest&page=&size=` | Accent- and case-insensitive (Turkish folding) on title and original title. Parameters are bound, and `%`/`_` in `q` are escaped. |
| GET | `/genres` | Genre list. |
| GET | `/onboarding?seed=` | A mixed pool of widely seen films from different eras and genres for the rating step. |
| GET | `/{id}` | Detail: overview (Wikipedia), directors, cast, themes (tag genome), keywords, ratings, plus attribution links. Includes your own entry (`my`) and the public reviews of users who do not hide their history. |
| GET | `/{id}/similar` | Content plus collaborative neighbours, with reasons. |

## Diary — `/api/me`

| Method | Path | Notes |
|---|---|---|
| PUT | `/me/movies/{movie_id}` | Partial update: `{watched?, watched_on?, rating? (0.5–5 in 0.5 steps; 0 clears), favorite?, watchlist?, not_interested?, review? (≤ 5000)}`. Rating or reviewing implies watched; watching removes the film from the watchlist. |
| GET | `/me/movies?kind=watched\|watchlist\|favorites\|rated\|reviews\|not_interested&sort=recent\|rating\|title\|year&page=&size=` | Your entries with film cards. |
| POST | `/me/onboarding` | `{ratings: {movie_id: stars}, favorites: [ids], fav_genres, discovery_mode}`. Needs at least 5 distinct films. |
| GET/POST | `/me/lists` | Custom lists `{name, description, is_public}`. |
| GET/PATCH/DELETE | `/me/lists/{id}` | Owner only (`404` otherwise). |
| POST/DELETE | `/me/lists/{id}/items[/{movie_id}]` | Add or remove a film. |
| GET | `/me/stats` | Counts, average rating, rating histogram, top genres/directors/decades, hours watched. |

## Recommendations — `/api/recommendations`

`POST /api/recommendations`

```json
{
  "query": "Interstellar gibi ama daha az bilinen, 2 saatten kısa",
  "genres": [], "exclude_genres": ["Horror"],
  "year_min": null, "year_max": null, "runtime_min": null, "runtime_max": null,
  "languages": [], "min_rating": null, "include_watched": false, "hidden_gems": false,
  "limit": 20, "offset": 0
}
```

The natural-language `query` is parsed (Turkish and English) into an `intent`. Explicit fields are
merged with it, and explicit values win. **Hard filters are always applied:** genre include/exclude,
year, runtime, language, minimum rating, hidden-gems popularity cap, and exclusion of already-watched
or "not interested" films. Response:

```json
{
  "intent": {"genres": [...], "exclude_genres": [...], "themes": [...], "references": ["Interstellar"],
             "runtime_max": 120, "year_min": null, "year_max": null, "languages": [], "mood": null,
             "hidden_gems": true, "...": "..."},
  "items": [{"id": 1, "title": "...", "year": 2014, "poster_url": "...", "genres": [...], "runtime": 110,
             "match": 92, "reasons": [{"type": "reference", "text": "“Interstellar” ile benzer temalar: ...", "tags": [...]}]}],
  "total_candidates": 812, "took_ms": 41, "profile_size": 37
}
```

`match` is the item's percentile within the candidate pool, not a calibrated probability.
`total_candidates` is the number of films that pass the hard filters.

| Method | Path | Notes |
|---|---|---|
| GET | `/recommendations/home` | `{rows: [{key, title, items}], profile_size}`. Rows: `for_you`, `gems` (lesser-known), and `because_<movieId>` ("because you liked X"). |
| POST | `/recommendations/feedback` | `{movie_id, event: shown\|opened\|dismissed\|saved, query?}`. Logged to `rec_events` for future learning; "not interested" itself is a diary flag. |

## Friend matching — `/api/discover`, `/api/matches`

| Method | Path | Notes |
|---|---|---|
| GET | `/discover?limit=` | Requires 18+, discovery on, and ≥ 5 rated films. Returns cards: public profile, `compatibility` (3–98), `reasons`, `common_watched`, `common_favorites`, `confidence`, top genres and favourite films. Excludes yourself, blocked users in either direction, people already swiped, and people who are not discoverable or are under 18. ~80% best matches, ~20% exploration. |
| POST | `/discover/swipe` | `{user_id, liked}`. A mutual like creates a match → `{"matched": true, "match": {...}}`. |
| GET | `/matches` | Your active matches, with last message and unread count. |
| GET | `/matches/{id}` | Detail: both profiles, compatibility breakdown, common films. Only the two participants (`404` for anyone else). |
| DELETE | `/matches/{id}` | Unmatch: closes messaging for both. |
| GET | `/matches/{id}/joint?limit=` | Joint recommendations unseen by **both**, each with per-person fit (`fit: {you, them}`) and reasons for each side. |
| GET/POST | `/matches/{id}/watchlist` | Shared watchlist `{movie_id}`. |
| PATCH/DELETE | `/matches/{id}/watchlist/{movie_id}` | Toggle "watched together" / remove. |
| POST/DELETE | `/users/{user_id}/block` | Block or unblock. Blocking also ends an existing match. |
| GET | `/me/blocks` | Your block list. |
| POST | `/reports` | `{user_id, reason: spam\|harassment\|inappropriate\|fake\|underage\|other, details}`. Stored for moderation. |

## Messages

| Method | Path | Notes |
|---|---|---|
| GET | `/matches/{id}/messages?before=<message id>&limit=` | History, newest last, 50 per page by default. Participants only. |
| POST | `/matches/{id}/messages` | `{body (1–2000), movie_id?}` (share a film card). Returns `404` after an unmatch or block. Rate-limited to 30/min. |
| POST | `/matches/{id}/read` | Marks the other person's messages as read. |

### WebSocket `/ws`

It authenticates with the same session cookie. The `Origin` header must be same-host or a configured CORS
origin (protection against cross-site WebSocket hijacking). Server → client events:

```json
{"type": "message", "message": {"id": 9, "match_id": 3, "body": "...", "movie": null, "created_at": "...", "mine": false, "read": false}}
{"type": "read", "match_id": 3}
{"type": "typing", "match_id": 3}
{"type": "match", "match_id": 3}
```

Client → server: `{"type": "typing", "match_id": 3}` and `{"type": "ping"}`. Messages are always *sent*
over REST (validated, rate-limited, persisted); the socket only pushes.

## Health

`GET /api/health` → `{"status": "ok", "catalogue_loaded": true, "movies": 13816, "semantic_search": true}`.
`semantic_search` is `false` until `python -m cinemate.ml.embed` has been run; the recommender then
falls back to the rule-based parser plus genome-tag matching.
