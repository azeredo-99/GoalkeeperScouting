"""
Read layer (repository) for `gk_performances`.

Calculates no metric -- reads what is already stored in the database (see
`gk_scouting.db.ingest`, which writes the output of
`build_scouting_table()` there). `build_scouting_table()` remains the only
place metrics are computed, but only inside the ingestion pipeline; this
module only reads the stored result.
"""

import pandas as pd
from sqlalchemy import Engine, create_engine, select

from .config import get_database_url
from .models import GKPerformance

# Returned columns, in model order: identity
# (player_name, competition_id, season_id) + every metric.
COLUMNS = tuple(column.name for column in GKPerformance.__table__.columns)


def load_gk_performances(engine: Engine | None = None) -> pd.DataFrame:
    """
    Read every row of `gk_performances` and return a flat DataFrame.

    One row = one (player_name, competition_id, season_id), exactly as the
    ingestion pipeline wrote it -- no aggregation, no recalculation, no
    special index. A player with performances in more than one
    competition/season appears in several rows; the caller decides how to
    collapse them, if needed.

    Without `engine`, one is created from `DATABASE_URL` (see
    `gk_scouting.db.config.get_database_url` -- raises `RuntimeError` with
    a clear message if the variable is not set). Passing an `engine` is
    mainly for tests.

    With no rows in the table, returns an empty DataFrame with the right
    columns (never one with no columns at all), so callers need no
    special cases.
    """

    owns_engine = engine is None
    if owns_engine:
        engine = create_engine(get_database_url())

    try:
        with engine.connect() as connection:
            rows = connection.execute(select(GKPerformance)).mappings().all()
    finally:
        if owns_engine:
            engine.dispose()

    if not rows:
        return pd.DataFrame(columns=list(COLUMNS))

    return pd.DataFrame(rows, columns=list(COLUMNS))
