"""
Alembic runtime environment.

`DATABASE_URL` must be exported in the environment that runs Alembic
(it is not read from `.env` automatically -- no dependency was added just
for that). See `.env.example` for the export command.
"""

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from gk_scouting.db.config import get_database_url  # noqa: E402
from gk_scouting.db.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata used by `--autogenerate` in future migrations. The first
# migration (versions/0001_create_gk_performances.py) was written by hand,
# not generated -- but keeping this configured avoids rewriting env.py
# when the next table is added.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    Generate the migration SQL without connecting to a real database.

    Useful to check migrations without Docker/Postgres:
        alembic upgrade head --sql
    """
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to a real database and apply the migrations."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_database_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
