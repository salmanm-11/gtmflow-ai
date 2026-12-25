from alembic import context

from app.database.session import engine
from app.models import Base

# LangGraph owns its own checkpoint tables.
IGNORED_PREFIXES = ("checkpoint",)


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and name.startswith(IGNORED_PREFIXES))


def run() -> None:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          include_object=include_object, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
