"""Operational commands: `python -m app.cli migrate | seed | reset-demo`."""

import sys
import time

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app.core.logging import configure_logging


def migrate() -> None:
    """Wait for the database, then apply migrations, checkpoint tables and scheduled jobs."""
    from alembic import command
    from alembic.config import Config

    from app.agents.graph import setup_checkpoints
    from app.database.session import engine, session_scope
    from app.workers.tasks import ensure_jobs

    for attempt in range(30):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            break
        except OperationalError:
            if attempt == 29:
                raise
            time.sleep(2)
    with engine.connect() as lock:  # several instances may start at once
        lock.execute(text("SELECT pg_advisory_lock(727274)"))
        command.upgrade(Config("alembic.ini"), "head")
        setup_checkpoints()
        with session_scope() as db:
            ensure_jobs(db)
        lock.execute(text("SELECT pg_advisory_unlock(727274)"))
    print("Database is ready")


def seed() -> None:
    from app.database.seed import DEMO_SLUG, seed_demo
    from app.database.session import session_scope
    from app.models import Workspace

    with session_scope() as db:
        if db.scalar(select(Workspace.id).where(Workspace.slug == DEMO_SLUG)):
            print("Demo data already exists")
            return
        print("Demo data created:", seed_demo(db))


def reset_demo() -> None:
    """Delete only the demo workspace and create it again."""
    from sqlalchemy import delete

    from app.database.seed import DEMO_SLUG
    from app.database.session import session_scope
    from app.models import Workspace

    with session_scope() as db:
        db.execute(delete(Workspace).where(Workspace.slug == DEMO_SLUG, Workspace.is_demo.is_(True)))
    seed()


if __name__ == "__main__":
    configure_logging("WARNING")
    commands = {"migrate": migrate, "seed": seed, "reset-demo": reset_demo}
    names = sys.argv[1:]
    if not names or any(n not in commands for n in names):
        sys.exit(__doc__)
    for name in names:
        commands[name]()
