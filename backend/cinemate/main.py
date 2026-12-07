"""CineMate API entry point.  Run:  uvicorn cinemate.main:app --port 8000"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import COOKIE_SECURE, CORS_ORIGINS, GUEST_ENABLED, POSTER_MODE, PRODUCTION, ROOT_DIR
from .db import Base, engine
from .routers import auth, diary, messages, movies, recs, social, users
from .security import client_ip, limiter

log = logging.getLogger("cinemate")
DIST = ROOT_DIR / "frontend" / "dist"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
LAZY_BOOTSTRAP = os.getenv("CINEMATE_LAZY_BOOTSTRAP", "0") == "1"
# Same-origin only in production ('self' covers wss:// to the same host in current browsers); the dev server
# proxies WebSockets from Vite, so development keeps ws:/wss:.
CONNECT_SRC = "'self'" if PRODUCTION else "'self' ws: wss:"


def init_db() -> None:
    from . import models  # noqa: F401 - register tables
    Base.metadata.create_all(engine)
    _migrate()


def _migrate() -> None:
    """Additive, idempotent schema changes for databases created by an older version (no Alembic yet)."""
    from sqlalchemy import inspect, text
    cols = {c["name"] for c in inspect(engine).get_columns("users")}
    if "is_guest" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN is_guest BOOLEAN NOT NULL DEFAULT FALSE"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_is_guest ON users (is_guest)"))


def _cleanup_guests() -> None:
    from .db import SessionLocal
    from .guest import cleanup_expired
    with SessionLocal() as db:
        n = cleanup_expired(db)
    if n:
        log.info("deleted %d expired guest accounts", n)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if LAZY_BOOTSTRAP:  # serverless: everything happens in ensure_ready() on the first request
        yield
        return
    init_db()
    _cleanup_guests()
    try:
        from .ml.catalog import get_catalog
        get_catalog()
        log.info("catalogue loaded")
    except FileNotFoundError:
        log.warning("Model artefacts missing - run `python -m cinemate.pipeline` first")
    yield


app = FastAPI(title="CineMate API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-Requested-With"])


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    if LAZY_BOOTSTRAP and path.startswith("/api/"):
        # serverless cold start: fetch data / encoder and prepare the DB on the first request of an instance
        from starlette.concurrency import run_in_threadpool

        from .deploy.bootstrap import ensure_ready
        try:
            await run_in_threadpool(ensure_ready)
        except (Exception, SystemExit) as e:  # noqa: BLE001 - report, do not crash the instance
            log.exception("bootstrap failed")
            return JSONResponse({"detail": "Sunucu hazırlanıyor ya da yapılandırma eksik. Birazdan tekrar dene.",
                                 "error": str(e)[:200] if not PRODUCTION else None}, status_code=503)
    # CSRF defence-in-depth (cookie is SameSite=Lax too): state-changing API calls must carry a custom
    # header, which browsers refuse to send cross-origin without a CORS preflight we don't allow.
    if path.startswith("/api/") and request.method in UNSAFE and request.headers.get("x-requested-with") != "cinemate" \
            and not request.headers.get("authorization", "").startswith("Bearer "):
        return JSONResponse({"detail": "CSRF kontrolü başarısız"}, status_code=403)
    if path.startswith("/api/"):  # global per-IP ceiling
        try:
            limiter.check(f"global:{client_ip(request)}", 600, 60)
        except Exception as e:  # HTTPException from limiter
            return JSONResponse({"detail": getattr(e, "detail", "Too many requests")}, status_code=429, headers=getattr(e, "headers", None))
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not path.startswith("/api/docs"):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: https://upload.wikimedia.org https://thumb.wikimedia.org https://image.tmdb.org; "
            f"style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src {CONNECT_SRC}; font-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if COOKIE_SECURE:  # served over HTTPS: browsers must never downgrade to plain HTTP
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def _tr_error(e: dict) -> str:
    """Turkish messages for Pydantic's built-in validation errors (custom validators are already Turkish)."""
    t, ctx, field = e.get("type", ""), e.get("ctx") or {}, str(e["loc"][-1]) if e.get("loc") else ""
    if t == "value_error":
        msg = str(e["msg"]).replace("Value error, ", "")
        return "Geçerli bir e-posta adresi gir" if "email address" in msg else msg
    return {
        "missing": f"Zorunlu alan eksik: {field}",
        "string_too_short": f"En az {ctx.get('min_length')} karakter olmalı",
        "string_too_long": f"En fazla {ctx.get('max_length')} karakter olabilir",
        "too_long": f"En fazla {ctx.get('max_length')} öğe seçilebilir",
        "date_from_datetime_parsing": "Geçerli bir tarih gir", "date_parsing": "Geçerli bir tarih gir",
        "greater_than_equal": f"En az {ctx.get('ge')} olmalı", "less_than_equal": f"En fazla {ctx.get('le')} olabilir",
        "int_parsing": "Sayı olmalı", "float_parsing": "Sayı olmalı", "literal_error": "Geçersiz seçenek",
        "string_pattern_mismatch": "Geçersiz değer",
    }.get(t, "Geçersiz istek")


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    errs = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": _tr_error(e)} for e in exc.errors()]
    return JSONResponse({"detail": errs[0]["message"] if errs else "Geçersiz istek", "errors": errs}, status_code=422)


for r in (auth.router, users.router, movies.router, diary.router, recs.router, social.router, messages.router):
    app.include_router(r)


@app.get("/api/health")
def health() -> dict:
    from .ml.catalog import _catalog
    return {"status": "ok", "catalogue_loaded": _catalog is not None, "movies": _catalog.n if _catalog else 0,
            "semantic_search": bool(_catalog and _catalog.text_emb is not None), "poster_mode": POSTER_MODE,
            "guest_mode": GUEST_ENABLED}


if DIST.exists():  # production: serve the built SPA from the same origin
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        f = (DIST / full_path).resolve()
        if full_path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
