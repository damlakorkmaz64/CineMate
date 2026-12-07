"""Isolated server for browser E2E tests.

Uses a throw-away SQLite file (data/e2e.db) so tests never touch the real local database, loads the
real catalogue, seeds a small demo community (from real MovieLens rating histories) for matching,
then serves API + built SPA on the given port.

    python -m cinemate.e2e_server --port 8765
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "e2e.db"


def _exit_with_parent() -> None:
    """Exit when the process that started us dies. On Windows the venv launcher spawns the real
    interpreter as a child that survives when Playwright kills the launcher, leaving the port busy."""
    import threading
    import time

    ppid = os.getppid()

    def alive() -> bool:
        if os.name != "nt":
            return os.getppid() == ppid
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000 | 0x1000, False, ppid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT -> still running
        finally:
            k.CloseHandle(h)

    def watch() -> None:
        while alive():
            time.sleep(1)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    _exit_with_parent()
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--demo", type=int, default=80)
    a = ap.parse_args()
    for suffix in ("", "-wal", "-shm"):
        Path(str(DB) + suffix).unlink(missing_ok=True)
    os.environ["CINEMATE_DATABASE_URL"] = f"sqlite:///{DB.as_posix()}"
    origin = f"http://127.0.0.1:{a.port},http://localhost:{a.port}"
    os.environ.setdefault("CINEMATE_CORS_ORIGINS", origin)
    os.environ["CINEMATE_RATE_LIMIT_MULTIPLIER"] = "10"  # isolated test server only; limits stay enforced

    from .etl.load_db import load
    from .seed_demo import seed

    load()
    seed(a.demo)
    import uvicorn

    from .main import app
    print(f"[e2e] serving on http://127.0.0.1:{a.port}", flush=True)
    sys.stdout.flush()
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
