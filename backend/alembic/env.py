"""Alembic environment.

Two things differ from the generated stub, both deliberate:

1. The URL comes from application settings unless the caller overrides it, so
   migrations always target the database the application is configured for. A
   migration run against a different database than the one under test is a
   Day-17 surprise waiting to happen.
2. The engine is built by `app.db.session.create_sync_engine`, which attaches
   the SQLite pragmas. Migrating with foreign keys switched off would produce a
   schema whose constraints are never actually exercised.
"""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context

# The backend package root, so `app.*` imports resolve when alembic is invoked
# from anywhere — the CLI, a test, or a container entrypoint.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.db.models import Base
from app.db.session import create_sync_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Caller-supplied URL wins; otherwise the application's own setting."""
    return config.get_main_option("sqlalchemy.url") or settings.sync_database_url


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting — for review before a real run."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live connection."""
    engine = create_sync_engine(_database_url())

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            # SQLite cannot ALTER most things in place; batch mode rewrites the
            # table instead. Without this, every future column change breaks the
            # local dev path while passing on Postgres.
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()

    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
