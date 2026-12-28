"""
Presentation helpers for the Player Profile -- pure, no UI framework.

Kept apart from `streamlit_app.py` on purpose: that script has side
effects on import (connects to the database via `load_data()`, calls
Streamlit), so it is not safe to import in tests. These functions only
format or pick values already computed; they never recalculate a metric
or touch the database.
"""

import pandas as pd

NO_ACTIONS_LABEL = "N/A — no recorded actions"


def format_metric(value, fmt: str = "{:.1f}", suffix: str = "", empty: str = "N/A") -> str:
    """
    Format a metric value for display.

    `NaN`/`None` NEVER become "0": missing data is always shown as missing
    (`empty`), never as a computed value. That is the real case of, for
    example, `sweeper_actions` for a goalkeeper who never left his line.
    """
    if pd.isna(value):
        return empty
    return f"{fmt.format(value)}{suffix}"


def format_percentage(value, empty: str = "N/A") -> str:
    return format_metric(value, "{:.1f}", "%", empty)


def format_count(value, empty: str = "N/A") -> str:
    return format_metric(value, "{:.0f}", "", empty)


def format_rate_p90(value, empty: str = "N/A") -> str:
    return format_metric(value, "{:.2f}", "", empty)


def format_distance_m(value, empty: str = "N/A") -> str:
    # Values arrive already converted to metres (see gk_scouting.units).
    return format_metric(value, "{:.1f}", " m", empty)


def context_label(row) -> str:
    """
    Readable label for a context (competition/season/minutes).

    Uses the raw IDs -- `gk_performances` has no competition names (the
    API resolves them).
    """
    return (
        f"Competition #{int(row['competition_id'])} · "
        f"Season #{int(row['season_id'])} · "
        f"{row['minutes']:.0f} min"
    )


def player_context_rows(performances: pd.DataFrame, player_name: str | None) -> pd.DataFrame:
    """
    Return the rows of `performances` for `player_name`, most reliable
    sample first (most minutes).

    Aggregates nothing: each row stays a distinct
    (player_name, competition_id, season_id) -- the base of the Player
    Profile's context selector. An unknown or `None` `player_name` returns
    an empty DataFrame (same columns), never an exception.
    """
    if performances.empty or player_name is None:
        return performances.iloc[0:0]

    rows = performances[performances["player_name"] == player_name]
    return rows.sort_values("minutes", ascending=False).reset_index(drop=True)
