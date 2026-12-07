# CineMate — portfolio summary

**A film diary that understands Turkish requests, recommends films you haven't seen with a reason for each one,
and introduces you to people whose taste genuinely matches yours.**

* Live demo: *(link added after the first deployment)*. Use **"Kayıt olmadan dene"** to try it without signing
  up. Guest sessions are sandboxed and deleted after 24 hours.
* Stack: Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL (Neon) · NumPy/SciPy · ONNX Runtime · React 19 ·
  TypeScript · Vite · Playwright · Vercel.
* Cost: **0**. No paid API, no LLM, no credit card. All ML runs on a CPU, in-process.

## The problem

Film apps either log what you watched (diaries) or push what is popular (catalogues). CineMate answers two
more personal questions:

1. *"What should I watch tonight?"*, asked in plain language: "Interstellar gibi ama daha az bilinen, 2
   saatten kısa".
2. *"Who would actually enjoy watching films with me?"* The answer comes from rating histories, not profile
   photos.

## What I built

| Area | Highlights |
|---|---|
| Data pipeline | Reproducible, resumable ETL: MovieLens 25M (checksum-verified), Wikidata SPARQL (people, languages, runtimes), Wikipedia summaries; cleaning, deduplication, quality report |
| Recommender | Hybrid of **PureSVD** (k=64, fold-in for new users), **tag-genome content vectors** (PCA-64) and popularity; separate warm and cold weights blended by profile size; MMR diversification; per-film explanations |
| Natural language | Rule-based Turkish/English parser for hard filters (genre with negation, decade, runtime, language, rating), moods, "like X" references; multilingual sentence embeddings for themes |
| Matching | 7-signal compatibility score (rating agreement with significance weighting, taste/CF vectors, overlap, genres, people, discovery appetite), **shrunk toward 50% when evidence is thin**; fair joint recommendations for matched pairs (least misery + average) |
| Product | Diary, half-star ratings, lists, stats, swipe deck, mutual-like matching, real-time chat with film sharing, shared watchlist, privacy controls, export and delete |
| Security | Argon2id, httpOnly SameSite cookies, CSRF header check, CSP, HSTS, rate limits, trusted-proxy IP handling, block/report, 18+ opt-in discovery |
| Deployment | Serverless on free tiers: a private, checksum-verified artefact archive fetched at cold start; a query encoder rebuilt to use ~4× less memory; Postgres advisory-lock bootstrap; a no-signup guest sandbox |

## Architecture

```
React SPA (Vercel CDN) ──/api──► FastAPI on a Vercel Python Function ──► Neon PostgreSQL
                                   │ in-process ML: PureSVD + content + NL parser + ONNX MiniLM encoder
                                   └ cold start: private artefact archive (SHA-256) + public model (pinned)
```

Details: [ARCHITECTURE.md](ARCHITECTURE.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

## Results (offline, MovieLens 25M, strong generalisation)

| | NDCG@10 | Coverage |
|---|---|---|
| Popularity baseline | 0.0737 | 1.1% |
| PureSVD k=64 | 0.1334 | 7.5% |
| **CineMate hybrid + MMR** | **0.1382** (+89% vs popularity) | 7.8% |

* Cold start (5 ratings): popularity wins on NDCG, as it usually does on MovieLens. I capped its weight anyway,
  keeping 87% of its NDCG with 52× its coverage. The reasoning is in [MODEL_REPORT.md](MODEL_REPORT.md).
* Matching, on a synthetic "taste twin" benchmark (a person's history split in two, **not** real friendships):
  - overlap case: MRR 0.96;
  - case with no common films: MRR 0.54 (random: 0.02);
  - pairs with 0–2 common films never score ≥ 80%.

## Engineering decisions worth noting

* **Honest numbers over pretty ones.** Match percentages are within-pool percentiles, not probabilities.
  Compatibility is shrunk toward 50% when evidence is thin. The demo community comes from real anonymous MovieLens
  raters, is labelled "Demo", and never sends fake messages.
* **Fitting a multilingual encoder into free-tier memory.** The MiniLM encoder is split into three parts:
  - a memory-mapped fp16 word table (192 MB, paged in on demand);
  - an ONNX graph without the embedding lookup (session 97 → 48 MB);
  - a SentencePiece tokenizer (~250 → ~30 MB).

  Outputs are unchanged: cosine 1.0, and token ids match on 17,820 of 17,821 catalogue texts.
* **Licensing taken seriously.** MovieLens is never redistributed publicly; it is fetched from a private
  repository at runtime. Only posters that are verifiably free on Wikimedia Commons are shown in public
  (605 of 13,488), each with its own credit line.
* **Guest mode without a data leak.** Guests can only see and interact with demo profiles. Real users never see
  guests. Guest accounts have no password, can't log in again, and are purged after 24 h.

## Tests

* 86 backend tests (unit, API, security, deployment, guest isolation, real-catalogue behaviour).
* 17 Vitest component tests.
* 14 Playwright end-to-end scenarios on desktop and mobile:
  - register → onboarding → recommendations;
  - natural-language filters;
  - opt-in discovery → mutual match → chat;
  - diary;
  - responsive layout;
  - guest sandbox.

Full report: [TEST_REPORT.md](TEST_REPORT.md).

## Limitations

* Catalogue ends in 2019: the tag genome only covers films up to then.
* Matching quality is measured on a synthetic proxy only; real signals (conversations) are needed.
* On free serverless hosting:
  - the first visit after a quiet period waits ~20–60 s for a cold start;
  - chat falls back to 4-second polling when WebSockets are unavailable;
  - rate limits are per instance.
* Most posters are hidden in public because their licences don't allow reuse.

## Screenshots

*(To be added from the live deployment: home with recommendations, natural-language results with
explanations, film page, swipe deck, chat, mobile layout.)*
