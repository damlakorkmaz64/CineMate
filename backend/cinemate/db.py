from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATABASE_URL


class Base(DeclarativeBase):
    pass


def normalise_url(url: str) -> str:
    """Hosted Postgres providers (Neon, Supabase, Render) hand out ``postgres://`` / ``postgresql://`` URLs;
    SQLAlchemy needs the driver named. We use psycopg 3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str = DATABASE_URL):
    url = normalise_url(url)
    if url.startswith("sqlite"):
        kw = {"connect_args": {"check_same_thread": False}}
    else:
        # Serverless Postgres (Neon) closes idle connections and scales to zero: test connections before
        # use, recycle them, and keep the pool small (free tiers cap concurrent connections).
        kw = {"pool_pre_ping": True, "pool_recycle": 280, "pool_size": 5, "max_overflow": 5}
    eng = create_engine(url, future=True, **kw)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):  # noqa: ANN001
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    return eng


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
