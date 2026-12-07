# Deploying CineMate (free tier only)

CineMate runs live at zero cost on **Vercel Hobby** (web app + Python API) with **Neon Free** (PostgreSQL).
No service in this guide needs a credit card or a time-limited trial. Two deployment profiles exist:

| Profile | Where | Files | Notes |
|---|---|---|---|
| **Serverless (recommended)** | Vercel + Neon | `vercel.json`, `api/index.py`, `requirements.txt`, `.python-version` | Static SPA on Vercel's CDN; FastAPI as one Python Function; data prepared lazily per instance |
| Container | any Docker host (e.g. Render Free) + Neon | `Dockerfile`, `cinemate/deploy/bootstrap.py` | Single long-running process; Render Free has 512 MB RAM and sleeps after 15 min |

## How the serverless deployment works

```
browser ──► Vercel CDN ── /assets, /index.html (frontend/dist, built by `npm run build`)
              │
              └─ /api/*, /ws ──► Python Function api/index.py (FastAPI, ASGI)
                                   │  first request of each instance (cold start, ~20–60 s):
                                   │   1. download the private artefact archive (GitHub, token) → /tmp/cinemate
                                   │      and verify its SHA-256
                                   │   2. build the low-memory query encoder from the public
                                   │      paraphrase-multilingual-MiniLM-L12-v2 ONNX model (pinned revision + SHA-256)
                                   │   3. load the film catalogue and the demo community into Postgres
                                   │      (only once, guarded by a Postgres advisory lock)
                                   └──► Neon PostgreSQL (users, diary, matches, messages)
```

* **Why a private archive?** MovieLens may not be redistributed publicly, and `data/` is never committed.
  `python -m cinemate.deploy.pack` produces `deploy_bundle/cinemate-artefacts.tar.gz` (~60 MB: trained models,
  processed catalogue, rating histories of 300 anonymous MovieLens users for the demo community). It goes into a
  **private** GitHub repository; the app downloads it with a read-only fine-grained token.
* **Why lazy?** A Vercel Function cannot write outside `/tmp`, and nothing persists between instances. Setting
  `CINEMATE_LAZY_BOOTSTRAP=1` (done in `api/index.py`) prepares everything on the first `/api` request. While that
  fails (e.g. a missing variable) `/api/*` answers `503` with a Turkish message; the next request retries.
* **Bundle size:** the Python dependencies are ~390 MB unpacked, under Vercel's 500 MB Python limit.
  `excludeFiles` in `vercel.json` keeps the frontend sources, tests and local data out of the function.

## One-time setup

### 1. Build the artefact archive (on the machine that ran the pipeline)

```powershell
cd backend
..\.venv\Scripts\python -m cinemate.deploy.pack
```

It prints the archive path and its **SHA-256**; keep the hash for step 4.

### 2. GitHub: two repositories

1. Create a **public** repository, e.g. `cinemate`, *empty* (no README, no licence, no .gitignore).
2. Create a **private** repository, e.g. `cinemate-data`, also empty.
3. Push the code to the public one (from the project root):
   ```powershell
   git remote add origin https://github.com/<you>/cinemate.git
   git push -u origin main
   ```
4. Push the archive to the private one (from a separate folder, never inside the code repository):
   ```powershell
   mkdir ..\cinemate-data; cd ..\cinemate-data; git init -b main
   copy ..\CineMate\deploy_bundle\cinemate-artefacts.tar.gz .
   git add .; git commit -m "CineMate artefacts"
   git remote add origin https://github.com/<you>/cinemate-data.git
   git push -u origin main
   ```
   (GitHub warns about files over 50 MB; the 100 MB hard limit is not reached.)
5. Create a **fine-grained personal access token**: GitHub → Settings → Developer settings → Personal access
   tokens → Fine-grained tokens → *Generate new token*. Repository access: **Only select repositories →
   `cinemate-data`**. Permissions: **Contents: Read-only** (nothing else). Pick an expiry you will remember to
   renew; when it expires the API answers 503 on the next cold start until you set a new token.

### 3. Neon: the database

1. Sign up at neon.com (GitHub login works, no card) and create a project (region close to your Vercel region,
   e.g. Frankfurt `aws-eu-central-1`, Postgres 17).
2. *Connect* → copy the connection string (`postgresql://…?sslmode=require`). The pooled (`-pooler`) host is
   fine. CineMate converts it to the psycopg 3 driver by itself.

### 4. Vercel: the app

1. Sign up at vercel.com with **Hobby** using your GitHub account, then *Add New → Project → Import* the public
   `cinemate` repository. Leave Framework Preset as *Other* and the build settings as they are (they come from
   `vercel.json`).
2. Before the first deploy, open *Environment Variables* and add (Production):

| Name | Value |
|---|---|
| `CINEMATE_SECRET_KEY` | 48+ random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `CINEMATE_DATABASE_URL` | the Neon connection string |
| `CINEMATE_ARTEFACTS_URL` | `https://github.com/<you>/cinemate-data/blob/main/cinemate-artefacts.tar.gz` |
| `CINEMATE_ARTEFACTS_SHA256` | the hash from step 1 |
| `CINEMATE_ARTEFACTS_TOKEN` | the fine-grained token (mark it *Sensitive*) |

3. Deploy. Open `https://<project>.vercel.app/api/health` once and wait for the first cold start (up to a minute
   while the catalogue is loaded into Postgres the very first time); then open the site.

The `github.com/.../blob/...` URL is turned into the GitHub contents API call by the app; a release asset API URL
(`https://api.github.com/repos/<you>/cinemate-data/releases/assets/<id>`) works too.

### Optional variables (defaults shown)

| Name | Default in production | Meaning |
|---|---|---|
| `CINEMATE_POSTERS` | `commons` | `commons` shows only freely licensed Wikimedia Commons posters; `none` hides all; `all` is for private use only (see DATA_SOURCES.md) |
| `CINEMATE_GUEST_ENABLED` | `1` | the no-signup demo ("Kayıt olmadan dene") |
| `CINEMATE_GUEST_TTL_HOURS` | `24` | guest sandboxes are deleted after this |
| `CINEMATE_GUEST_MAX_ACTIVE` | `300` | cap on concurrent guest sandboxes |
| `CINEMATE_SEED_DEMO` | `1` | load the demo community on first start |
| `CINEMATE_KDF_CONCURRENCY` | `2` | parallel Argon2 hashes per instance (64 MiB each) |

`api/index.py` sets `CINEMATE_ENV=production`, `CINEMATE_DATA_DIR=/tmp/cinemate`, `CINEMATE_TRUST_PROXY=1` and
`CINEMATE_CLIENT_IP_HEADER=x-real-ip` (Vercel's edge overwrites this header, so clients cannot spoof it).

## Updating

* **Code:** push to `main`; Vercel builds and deploys automatically.
* **Data / models:** rerun the pipeline, `python -m cinemate.deploy.pack`, push the new archive to the private
  repository and update `CINEMATE_ARTEFACTS_SHA256`, then redeploy. When the catalogue size changes the films
  table is reloaded on the next cold start; user data stays.

## Known limits of the free serverless setup (honest list)

* **Cold starts:** an idle instance is recycled; the next visitor waits ~20–60 s while data is fetched and the
  encoder is built. Later requests are fast (NL recommendations 0.02–0.6 s in the production smoke test).
* **Real-time chat:** Vercel WebSockets are in beta and connections end at the function's max duration (300 s);
  two people may be on different instances. The client therefore also polls messages every 4 s and the unread
  count every 30 s, so chat works without WebSockets, just with a few seconds of delay.
* **Rate limits** are counted per instance (in memory), so they are weaker than on a single server. Argon2,
  CSRF checks, CSP and auth checks are unchanged.
* **Neon Free:** a small storage cap and 100 compute-hours a month (check neon.com/pricing); the database sleeps when idle and
  wakes in about a second.
* MovieLens licence: research/non-commercial use. A non-commercial portfolio demo with attribution is the
  intended use; ask GroupLens if you plan anything beyond that.

## Container profile (alternative)

`docker build -t cinemate .` then run with the same variables plus `PORT`. `python -m cinemate.deploy.bootstrap`
does the same preparation eagerly before starting uvicorn. This image was not built on the development
machine (Docker was not available there); the same steps were verified in a clean virtual environment instead.
