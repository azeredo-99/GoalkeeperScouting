"""
Ingestion pipeline: build_scouting_table(context_columns=CONTEXT_COLUMNS)
-> records upserted into gk_performances.

This module recalculates no metric -- it calls gk_scouting.metrics as it
is (see `ingest()`). Its only job is to turn that output into the table's
shape and handle persistence (idempotent upsert).
"""

import math
from typing import Any

import pandas as pd
from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert as pg_insert

from gk_scouting.metrics import CONTEXT_COLUMNS, build_scouting_table

from .models import GKPerformance

# Explicit mapping: "player" (index level name produced by
# build_scouting_table) -> "player_name" (table column). The other columns
# (competition_id, season_id and every metric) have the same name on both
# sides, so they need no mapping.
_INDEX_RENAME = {"player": "player_name"}

# Every column gk_performances requires, in model order. Single source of
# truth: GKPerformance (models.py) -- not a hand-copied list, so it never
# drifts from the real schema/migration.
REQUIRED_COLUMNS = tuple(column.name for column in GKPerformance.__table__.columns)

_KEY_COLUMNS = ("player_name", "competition_id", "season_id")


class MissingColumnsError(RuntimeError):
    """
    Raised when build_scouting_table's output no longer has a column
    gk_performances needs.

    It always means metrics.py changed in a way that breaks the database
    schema -- patching it here (say, by inventing a default) would hide the
    problem. Either the schema evolves (new migration) or
    build_scouting_table produces the column again.
    """


def table_to_records(table: pd.DataFrame) -> list[dict[str, Any]]:
    """
    Convert the output of
    build_scouting_table(events, gk_events, gk_passes, context_columns=CONTEXT_COLUMNS)
    into records ready to upsert into gk_performances.

    Expects a (player, competition_id, season_id) MultiIndex -- exactly
    what build_scouting_table returns when called with context_columns.
    Raises ValueError with a clear message if the index has another shape
    (for example, when the source events had no context columns and
    build_scouting_table fell back to the plain per-player index -- see
    that function's docstring).
    """

    expected_index = ["player", *CONTEXT_COLUMNS]

    if list(table.index.names) != expected_index:
        raise ValueError(
            "build_scouting_table did not return the expected index "
            f"{expected_index}; got {list(table.index.names)}. "
            "This happens when the source events have no context columns "
            "(competition_id/season_id) -- check that the loaded dataset "
            "is the multi-competition one "
            "(data/events_extended.pkl), not events_full_wc2022.pkl."
        )

    frame = table.reset_index().rename(columns=_INDEX_RENAME)

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise MissingColumnsError(
            f"build_scouting_table no longer produces column(s) {missing}, "
            "required by gk_performances. The ingestion pipeline stopped "
            "instead of writing incomplete data."
        )

    frame = frame[list(REQUIRED_COLUMNS)]

    return [
        {key: _to_sql_value(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def _to_sql_value(value: Any) -> Any:
    """
    Turn a pandas/numpy cell value into a native Python type.

    NaN becomes None (SQL NULL), never the floating-point NaN -- "no data"
    (e.g. a goalkeeper who never left his line) and "not-a-number" are not
    the same thing, and a FLOAT NaN stored in the database would be read
    back as a present value, not as missing data.
    """

    if value is None:
        return None

    if isinstance(value, float) and math.isnan(value):
        return None

    if hasattr(value, "item"):  # escalar numpy (int64, float64, ...)
        value = value.item()
        if isinstance(value, float) and math.isnan(value):
            return None

    return value


def build_upsert_statement(records: list[dict[str, Any]]):
    """
    Build (without running) the upsert statement for `records`.

    Uses INSERT ... ON CONFLICT (player_name, competition_id, season_id)
    DO UPDATE -- the table's unique key (constraint pk_gk_performances) --
    so running the pipeline again updates existing rows instead of
    duplicating them. This SQL statement, not Python logic, is what makes
    the pipeline idempotent.
    """

    if not records:
        raise ValueError("No records to upsert (records is empty).")

    stmt = pg_insert(GKPerformance).values(records)

    update_columns = {
        column: getattr(stmt.excluded, column)
        for column in REQUIRED_COLUMNS
        if column not in _KEY_COLUMNS
    }

    return stmt.on_conflict_do_update(
        constraint="pk_gk_performances",
        set_=update_columns,
    )


def ingest(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
    gk_passes: pd.DataFrame,
    connection: Connection,
    shots: pd.DataFrame | None = None,
) -> int:
    """
    Run the full pipeline: metrics -> transformation -> upsert.

    Reuses build_scouting_table unchanged -- the only scouting logic here
    is the call itself. `connection` is an open SQLAlchemy connection; the
    transaction lifecycle (commit/rollback) belongs to the caller (see
    ingest_performances.py).

    Returns the number of records upserted.
    """

    table = build_scouting_table(
        events,
        gk_events,
        gk_passes,
        context_columns=CONTEXT_COLUMNS,
        shots=shots,
    )

    # Without Shot events there is no xG to read: the goals-prevented
    # columns are stored as NULL (missing), never 0.
    for column in ("expected_goals_conceded", "goals_prevented", "goals_prevented_p90"):
        if column not in table.columns:
            table[column] = float("nan")

    # Every row produced by this pipeline comes from StatsBomb events,
    # never from another source -- see the provenance note in db/models.py.
    table["source"] = "statsbomb"

    records = table_to_records(table)
    statement = build_upsert_statement(records)

    connection.execute(statement)

    return len(records)
