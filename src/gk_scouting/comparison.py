"""
Pure functions for the Compare page.

Each player in the comparison keeps his own context (competition_id,
season_id) -- never the most-minutes row used as a fallback on other
pages. Kept separate for the same reason as `presentation.py` and
`discovery.py`: testable without a UI or a database.
"""

import pandas as pd


def build_comparison_table(rows) -> pd.DataFrame:
    """
    Put the chosen context rows (one per player, each already the row for
    `(player_name, competition_id, season_id)` selected for that player)
    into one table indexed by `player_name` -- the shape `plot_radar()`
    and the comparison metric table expect.

    `rows` is an iterable of `pd.Series` (one per player, usually from
    `player_context_rows`). Nothing is recalculated or aggregated: it only
    assembles rows already chosen. `None` entries are skipped (player
    without a matching row).
    """
    valid_rows = [row for row in rows if row is not None]

    if not valid_rows:
        return pd.DataFrame()

    table = pd.DataFrame(valid_rows).set_index("player_name")
    table.index.name = "player"
    return table
