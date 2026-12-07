"""HTTP helpers with polite defaults (User-Agent, retries, certifi-verified TLS)."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

import requests

from ..config import USER_AGENT

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def get(url: str, *, params=None, retries: int = 4, timeout: int = 60, **kw) -> requests.Response:
    for attempt in range(retries):
        try:
            r = _session.get(url, params=params, timeout=timeout, **kw)
            if r.status_code == 429 or r.status_code >= 500:
                wait = int(r.headers.get("Retry-After", 2 ** (attempt + 1)))
                time.sleep(min(wait, 60))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"GET failed after retries: {url}")


def download(url: str, dest: Path, md5: str | None = None) -> Path:
    """Stream a file to disk (resumable-safe via temp file) and optionally verify md5."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (md5 is None or _md5(dest) == md5):
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    with _session.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    if md5 and _md5(tmp) != md5:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"Checksum mismatch for {url}")
    tmp.replace(dest)
    return dest


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
