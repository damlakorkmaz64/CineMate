"""CineMate API entry point.  Run:  uvicorn cinemate.main:app --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import CORS_ORIGINS, ROOT_DIR
from .db import Base, engine
from .routers import auth, diary, messages, movies, recs, social, users
from .security import limiter

log = logging.getLogger("cinemate")
DIST = ROOT_DIR / "frontend" / "dist"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def init_db() -> None:
    from . import models  # noqa: F401 - register tables
    Base.metadata.create_all(engine)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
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
    # CSRF defence-in-depth (cookie is SameSite=Lax too): state-changing API calls must carry a custom
    # header, which browsers refuse to send cross-origin without a CORS preflight we don't allow.
    if path.startswith("/api/") and request.method in UNSAFE and request.headers.get("x-requested-with") != "cinemate" \
            and not request.headers.get("authorization", "").startswith("Bearer "):
        return JSONResponse({"detail": "CSRF kontrolü başarısız"}, status_code=403)
    if path.startswith("/api/"):  # global per-IP ceiling
        try:
            limiter.check(f"global:{request.client.host if request.client else '-'}", 600, 60)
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
            "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' ws: wss:; font-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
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
            "semantic_search": bool(_catalog and _catalog.text_emb is not None)}


if DIST.exists():  # production: serve the built SPA from the same origin
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        f = (DIST / full_path).resolve()
        if full_path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
