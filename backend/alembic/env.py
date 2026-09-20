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

import logging
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context

# The backend package root, so `app.*` imports resolve when alembic is invoked
# from anywhere — the CLI, a test, or a container entrypoint.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings

# Imported for its side effect: declaring the P7.3 serving tables on `Base`.
# Without it `target_metadata` describes only the P0 spine, and the next
# autogenerate would cheerfully propose dropping four tables full of history.
from app.db import records  # noqa: F401  (deliberately unused; imported to register)
from app.db.models import Base
from app.db.session import create_sync_engine

config = context.config

if config.config_file_name is not None and not logging.getLogger().handlers:
    # Two compounding gotchas in `logging.config.fileConfig`, not one.
    #
    # `disable_existing_loggers` defaults to True and disables every logger
    # already registered in the process that `alembic.ini`'s `[loggers]`
    # section does not explicitly name (only `root`, `sqlalchemy`, `alembic`
    # are) — `disable_existing_loggers=False` fixes that half.
    #
    # It is not the whole fix: `fileConfig` *also* unconditionally replaces
    # the root logger's handler list with whatever `[handler_console]`
    # configures, regardless of that flag. Under `pytest`, that silently
    # ejects the handler `caplog` attaches to root — a migration test's own
    # `caplog.records` would come back empty for anything logged afterward,
    # discovered because a real one did.
    #
    # The guard is the standard fix for both at once: only let this file
    # configure logging when nothing has configured it yet, i.e. this is a
    # genuinely fresh standalone process (the real `alembic upgrade head` CLI,
    # or `docker compose`'s migration step) rather than a call made
    # programmatically from inside an already-logging-configured process
    # (pytest, or the FastAPI app's own startup path) that owns its handlers
    # and must keep them.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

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
