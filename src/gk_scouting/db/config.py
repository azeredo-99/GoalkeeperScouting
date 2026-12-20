"""
Database connection settings, from an environment variable.

There is no password or connection string hard-coded anywhere: it all
comes from `DATABASE_URL`. Locally that variable is set in a `.env` file
(never committed -- see `.env.example` and `.gitignore`) and read by
`docker-compose.yml` or by whoever runs the migration scripts.
"""

import os


def get_database_url() -> str:
    """
    Return the SQLAlchemy connection string from `DATABASE_URL`.

    Raises `RuntimeError` with a clear message instead of using a default
    -- a silent default (e.g. localhost with a fixed password) is exactly
    the kind of hard-coded secret this module exists to avoid.
    """

    url = os.environ.get("DATABASE_URL")

    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env and adjust "
            "the values, or export DATABASE_URL in the environment before "
            "running migrations or the application."
        )

    return url
