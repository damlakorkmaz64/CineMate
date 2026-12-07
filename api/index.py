"""Vercel entry point: the FastAPI app as a Python Function (ASGI).

Vercel serves the built SPA (frontend/dist) from its CDN and routes /api/* and /ws here (see vercel.json).
The function filesystem is read-only, so data and the query encoder are prepared lazily in /tmp on the
first request of each instance (cinemate.deploy.bootstrap.ensure_ready). Required settings are listed in
DEPLOYMENT.md; secrets live only in Vercel's environment variables.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("CINEMATE_ENV", "production")
os.environ.setdefault("CINEMATE_LAZY_BOOTSTRAP", "1")
os.environ.setdefault("CINEMATE_DATA_DIR", "/tmp/cinemate")
os.environ.setdefault("CINEMATE_TRUST_PROXY", "1")
os.environ.setdefault("CINEMATE_CLIENT_IP_HEADER", "x-real-ip")  # set by Vercel's edge on every request
os.environ.setdefault("OMP_NUM_THREADS", "1")

from cinemate.main import app  # noqa: E402,F401  (Vercel looks for a top-level `app`)
