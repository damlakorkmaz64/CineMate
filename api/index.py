"""Vercel entry point: the FastAPI app as a Python Function (ASGI).

Vercel serves the built SPA (frontend/dist) from its CDN and routes /api/* and /ws here (see vercel.json).
The function filesystem is read-only, so data and the query encoder are prepared lazily in /tmp on the
first request of each instance (cinemate.deploy.bootstrap.ensure_ready). Required settings are listed in
DEPLOYMENT.md; secrets live only in Vercel's environment variables.
"""
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("CINEMATE_ENV", "production")
os.environ.setdefault("CINEMATE_LAZY_BOOTSTRAP", "1")
os.environ.setdefault("CINEMATE_DATA_DIR", "/tmp/cinemate")
os.environ.setdefault("CINEMATE_TRUST_PROXY", "1")
os.environ.setdefault("CINEMATE_CLIENT_IP_HEADER", "x-real-ip")  # set by Vercel's edge on every request
os.environ.setdefault("OMP_NUM_THREADS", "1")

try:
    from cinemate.main import app  # noqa: F401  (Vercel looks for a top-level `app`)
except Exception as exc:  # noqa: BLE001
    # A crash here would only show Vercel's generic FUNCTION_INVOCATION_FAILED page. Log the full traceback
    # (Vercel → Logs) and answer 503 with the exception type and where it was raised: never the message
    # itself, which may contain configuration values.
    traceback.print_exc()
    _frames = traceback.extract_tb(exc.__traceback__)
    _where = next((f"{Path(f.filename).name}:{f.lineno}" for f in reversed(_frames) if "cinemate" in f.filename),
                  f"{Path(_frames[-1].filename).name}:{_frames[-1].lineno}" if _frames else "?")
    _info = f'{{"detail":"Sunucu başlatılamadı. Yapılandırmayı kontrol et.","error":"{type(exc).__name__}","at":"{_where}"}}'
    _body = _info.encode()

    async def app(scope, receive, send):  # minimal ASGI fallback
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 503,
                    "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": _body})
