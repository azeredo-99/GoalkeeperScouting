"""
Pure functions for Discover (search by name + discovery by filter).

Testable without a UI or a database connection. No function here computes
a new metric -- they work on `performances`, already loaded from
`gk_performances` (see `gk_scouting.db.repository.load_gk_performances`),
and on the market lookup the API already builds -- no new data source.

Each row of `performances` stays a distinct
(player_name, competition_id, season_id) in all these functions: none
aggregates or mixes different contexts of the same player.
"""

import pandas as pd

from .market_data import calculate_age


def search_by_name(performances: pd.DataFrame, query: str) -> pd.DataFrame:
    """
    Search by name, partial and case-insensitive.

    Returns EVERY context row of the matching player(s) -- a player with
    several competitions/seasons appears in several rows, never
    aggregated.

    An empty search (or only spaces) returns an empty result, not the
    whole table -- so "not searched yet" is not confused with "these are
    all the results".
    """
    query = (query or "").strip()

    if not query or performances.empty:
        return performances.iloc[0:0]

    mask = (
        performances["player_name"]
        .str.casefold()
        .str.contains(query.casefold(), regex=False, na=False)
    )
    return performances[mask].reset_index(drop=True)


def enrich_with_market(
    performances: pd.DataFrame,
    market_lookup: dict,
    season_reference_dates: dict | None = None,
) -> pd.DataFrame:
    """
    Add `current_club_name`, `market_value_in_eur` and `age` to each row,
    from `market_lookup` (player_name -> market row, already resolved by
    the name matching against Transfermarkt -- not a new data source).

    `season_reference_dates` is an optional map
    `(competition_id, season_id) -> pd.Timestamp` (see
    `market_data.season_reference_date`), so the age is the one in the
    row's own season -- never today's age, which has nothing to do with a
    historical performance sample. Without the map, each age falls back
    to `calculate_age`'s default (today's age); callers should always pass
    it when the data covers past seasons, which is the case for this whole
    project.

    A player with no market match gets `None`/`NaN` in those three
    columns, never removed and never made up.
    """
    columns = ["current_club_name", "market_value_in_eur", "age"]

    if performances.empty:
        return performances.assign(**{column: pd.Series(dtype="object") for column in columns})

    def _market_row(name):
        return market_lookup.get(name)

    def _club(name):
        row = _market_row(name)
        if row is None:
            return None
        club = row.get("current_club_name")
        return None if pd.isna(club) else club

    def _value(name):
        row = _market_row(name)
        return None if row is None else row.get("market_value_in_eur")

    def _age(perf_row):
        market_row = _market_row(perf_row["player_name"])
        if market_row is None:
            return None
        as_of = None
        if season_reference_dates is not None:
            as_of = season_reference_dates.get((perf_row["competition_id"], perf_row["season_id"]))
            if as_of is None:
                # Unknown season: no age, rather than today's age.
                return None
        return calculate_age(market_row.get("date_of_birth"), as_of=as_of)

    result = performances.copy()
    result["current_club_name"] = result["player_name"].map(_club)
    result["market_value_in_eur"] = result["player_name"].map(_value)
    result["age"] = result.apply(_age, axis=1)
    return result


def filter_candidates(
    df: pd.DataFrame,
    *,
    competition_id: int | None = None,
    season_id: int | None = None,
    min_minutes: float | None = None,
    max_age: float | None = None,
    min_market_value: float | None = None,
    max_market_value: float | None = None,
    min_save_pct: float | None = None,
    min_sweeper_actions_p90: float | None = None,
    min_pass_success_pct: float | None = None,
    min_long_ball_pct: float | None = None,
) -> pd.DataFrame:
    """
    Apply explicit filters, one at a time, all optional.

    `None` in a filter means "no restriction on that criterion" -- the
    explicit "all competitions/seasons" choice in the UI maps to
    `competition_id=None`/`season_id=None`, never to a hidden default.

    Age and market value can only filter rows where that data exists: a
    player with no market match is left out when one of those filters is
    active (he cannot be evaluated, so he does not pass), but stays in
    when those filters are not used.

    The performance filters use the same columns already computed by
    `metrics.py` -- no recalculation, no new metric. Same rule for missing
    values: a row without the value (e.g. no sweeper actions) cannot meet
    a minimum, so it is left out when that filter is active.
    """

    result = df

    if competition_id is not None:
        result = result[result["competition_id"] == competition_id]

    if season_id is not None:
        result = result[result["season_id"] == season_id]

    if min_minutes is not None:
        result = result[result["minutes"] >= min_minutes]

    if max_age is not None:
        result = result[result["age"].notna() & (result["age"] <= max_age)]

    if min_market_value is not None:
        result = result[
            result["market_value_in_eur"].notna()
            & (result["market_value_in_eur"] >= min_market_value)
        ]

    if max_market_value is not None:
        result = result[
            result["market_value_in_eur"].notna()
            & (result["market_value_in_eur"] <= max_market_value)
        ]

    if min_save_pct is not None:
        result = result[result["save_pct"].notna() & (result["save_pct"] >= min_save_pct)]

    if min_sweeper_actions_p90 is not None:
        result = result[
            result["sweeper_actions_p90"].notna()
            & (result["sweeper_actions_p90"] >= min_sweeper_actions_p90)
        ]

    if min_pass_success_pct is not None:
        result = result[
            result["pass_success_pct"].notna()
            & (result["pass_success_pct"] >= min_pass_success_pct)
        ]

    if min_long_ball_pct is not None:
        result = result[
            result["long_ball_pct"].notna() & (result["long_ball_pct"] >= min_long_ball_pct)
        ]

    return result.reset_index(drop=True)


def available_competitions(performances: pd.DataFrame) -> list[int]:
    """Distinct competition_id values actually present in the data."""
    if performances.empty:
        return []
    return sorted(performances["competition_id"].dropna().unique().tolist())


def available_seasons(performances: pd.DataFrame, competition_id: int | None = None) -> list[int]:
    """
    Distinct season_id values present in the data.

    If `competition_id` is given, only that competition's seasons -- so
    the season selector never offers combinations that do not exist.
    """
    if performances.empty:
        return []

    rows = performances
    if competition_id is not None:
        rows = rows[rows["competition_id"] == competition_id]

    return sorted(rows["season_id"].dropna().unique().tolist())
