"""
Pure presentation functions for Similarity.

They do NOT change or recalculate anything in `similarity_engine.py` --
they only arrange the result of `find_similar_goalkeepers()` /
`explain_similarity()` for display, always with each candidate's context
(competition/season/minutes). `similar` (the DataFrame returned by
`find_similar_goalkeepers`) does not carry `competition_id`/`season_id`
-- only `similarity_pct`, `similarity`, `minutes` and the
`STYLE_FEATURES`. So each candidate's context is read from `table`,
which has it.
"""

import pandas as pd


def reference_context(table: pd.DataFrame, target_player: str) -> pd.Series | None:
    """
    Context (competition/season/minutes, among other columns) of the
    reference player, as used by `find_similar_goalkeepers()` -- which
    always works on `table` (one row per player, the one with the most
    minutes when there are several). Returns `None` if the player is not
    in `table` (usually because he does not reach the sample's minimum
    minutes).
    """
    if target_player not in table.index:
        return None
    return table.loc[target_player]


def build_similarity_rows(
    similar: pd.DataFrame,
    table: pd.DataFrame,
    target_player: str,
    market_lookup: dict,
    explain_fn,
    features,
) -> list[dict]:
    """
    Build one display row per candidate in `similar` (the result of
    `find_similar_goalkeepers`, used as is, without re-sorting or
    re-filtering).

    Each row includes:

    - `similarity_pct`, exactly as computed;
    - context (`competition_id`, `season_id`, `minutes`), read from
      `table` -- never made up or aggregated across candidates;
    - market data, through `market_lookup` (the map the app already has,
      not a new data source);
    - `explanation`, the result of `explain_fn` (usually
      `explain_similarity`) called with its arguments unchanged.

    The order is `similar.index`'s -- not re-sorted here, so `rank`
    reflects exactly what `find_similar_goalkeepers` computed.
    """

    rows = []

    for rank, candidate in enumerate(similar.index, start=1):

        context = table.loc[candidate] if candidate in table.index else None
        market = market_lookup.get(candidate)

        rows.append(
            {
                "rank": rank,
                "player_name": candidate,
                "similarity_pct": float(similar.loc[candidate, "similarity_pct"]),
                "competition_id": (
                    int(context["competition_id"]) if context is not None else None
                ),
                "season_id": (
                    int(context["season_id"]) if context is not None else None
                ),
                "minutes": (
                    float(context["minutes"]) if context is not None else None
                ),
                "current_club_name": (
                    None if market is None else market.get("current_club_name")
                ),
                "market_value_in_eur": (
                    None if market is None else market.get("market_value_in_eur")
                ),
                "explanation": explain_fn(
                    table,
                    target_player,
                    candidate,
                    features=features,
                ),
            }
        )

    return rows
