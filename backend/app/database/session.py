"""Engine, sessions and the post-commit task outbox."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_settings = get_settings()
engine = create_engine(
    _settings.database_url,
    pool_size=_settings.db_pool_size,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=1800,
    connect_args={"connect_timeout": 10, "options": "-c statement_timeout=60000 -c timezone=utc"},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit on success, roll back on any error."""
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


@contextmanager
def advisory_lock(key: str) -> Iterator[bool]:
    """Cross-process lock on its own connection, so commits inside the block keep it held."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        got = bool(conn.scalar(text("SELECT pg_try_advisory_lock(hashtext(:k))"), {"k": key}))
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": key})


def enqueue(session: Session, task: str, **kwargs: Any) -> None:
    """Queue a background task that is dispatched only if this transaction commits."""
    session.info.setdefault("outbox", []).append((task, kwargs))


@event.listens_for(Session, "after_commit")
def _dispatch_outbox(session: Session) -> None:
    tasks = session.info.pop("outbox", [])
    if tasks:
        from app.workers.dispatch import dispatch

        for name, kwargs in tasks:
            dispatch(name, **kwargs)


@event.listens_for(Session, "after_rollback")
def _clear_outbox(session: Session) -> None:
    session.info.pop("outbox", None)
