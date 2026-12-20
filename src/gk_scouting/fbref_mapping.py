"""
gk_scouting.fbref_mapping
--------------------------
Pure transformation (no network or database I/O) of FBref goalkeeper
statistics (the basic "Goalkeeping" table, via `soccerdata`, CSVs in
data/raw/fbref/2024-25/) into the `gk_performances` schema.

Deliberately limited to what soccerdata 1.9.1's `keeper` table contains --
`keeper_adv` is not available in that version. Sweeping/Distribution
fields have no equivalent in this source and are always `None`, never `0`
-- missing data is not poor performance (same rule as metrics.py).

Definition differences, recorded rather than hidden:

* `shots_faced` (StatsBomb, metrics.py) = shots on target + off target.
  Here it comes from `SoTA` (Shots on Target Against) -- shots on target
  ONLY. Same name, different metric.
* `save_pct`: for a player with one row (one club in the season), FBref's
  own `Save%` is used as is -- their formula may treat edge cases (e.g.
  penalties) slightly differently from ours, and there is no point
  pretending to a precision we do not have. It is only recalculated when
  two rows of the same player are combined (see
  `aggregate_multi_club_rows`), because then no single FBref `Save%`
  applies -- two percentages from different samples cannot be averaged.

That is why `gk_performances.source` exists: even fields that "map
directly" to StatsBomb are not the same metric.
"""

from pathlib import Path

import pandas as pd

SOURCE = "fbref"

# Synthetic IDs -- outside the competition_id/season_id range StatsBomb
# Open Data uses (the largest real competition_id is 1267). A single
# season_id shared by the 5 leagues, just as StatsBomb reuses a season_id
# across competitions of the same year (e.g. season_id 27 = 2015/16 for
# La Liga/Premier League/Serie A/Ligue 1).
FBREF_SEASON_ID = 900001
FBREF_SEASON_NAME = "2024/2025"

# Key = value of the "league" column in the CSVs (from soccerdata).
FBREF_COMPETITIONS = {
    "ENG-Premier League": (900001, "Premier League"),
    "ESP-La Liga": (900002, "La Liga"),
    "GER-Bundesliga": (900003, "1. Bundesliga"),
    "ITA-Serie A": (900004, "Serie A"),
    "FRA-Ligue 1": (900005, "Ligue 1"),
}

# File name (see fetch_fbref_gk_2024_25.py) -> value of the "league" column
# inside that CSV. Avoids guessing the file name from the dict above -- the
# two vocabularies (file name vs. soccerdata league code) are independent
# on purpose.
RAW_CSV_FILES = [
    "ENG_Premier_League_keeper.csv",
    "ESP_La_Liga_keeper.csv",
    "GER_Bundesliga_keeper.csv",
    "ITA_Serie_A_keeper.csv",
    "FRA_Ligue_1_keeper.csv",
]

# Columns summed when combining a player with more than one club in the
# same season. `Save%` and `CS%` are left out on purpose -- they are
# derived and recalculated after the sum (see aggregate_multi_club_rows).
_SUMMABLE_COLUMNS = [
    "MP", "Starts", "90s", "GA", "SoTA", "Saves", "W", "D", "L",
    "PKatt", "PKA", "PKsv", "PKm", "Min",
]

# Final columns this module fills in every row it returns -- exactly those
# in GKPerformance, plus `source`. Sweeping/Distribution are listed only to
# make it explicit that they are always None for this source (see
# _NEVER_AVAILABLE_FIELDS).
GK_PERFORMANCE_COLUMNS = [
    "minutes", "shots_faced", "shots_saved", "goals_conceded", "save_pct",
    "shots_faced_p90", "expected_goals_conceded", "goals_prevented",
    "goals_prevented_p90", "high_balls_faced", "high_balls_claimed",
    "high_balls_punched", "high_ball_stop_pct", "sweeper_actions",
    "sweeper_actions_outside_box", "sweeper_outside_box_p90",
    "sweeper_claim_pct", "avg_distance_from_goal",
    "max_distance_from_goal", "sweeper_actions_p90", "total_passes",
    "pass_success_pct", "avg_pass_length", "long_ball_pct", "source",
]

# Fields this source never fills. A separate list so it is clear, reading
# the code, that this is a decision (FBref's `keeper_adv` table is not
# available in this soccerdata version), not an oversight.
_NEVER_AVAILABLE_FIELDS = [
    "sweeper_actions", "sweeper_actions_p90", "avg_distance_from_goal",
    "max_distance_from_goal", "total_passes", "pass_success_pct",
    "avg_pass_length", "long_ball_pct",
    # The PSxG columns of the 2024/25 keepersadv export are empty, like
    # the sweeper/passing ones, so goals prevented is never available.
    "expected_goals_conceded", "goals_prevented", "goals_prevented_p90",
    # Crosses (Opp/Stp/Stp%) are empty in the same export.
    "high_balls_faced", "high_balls_claimed", "high_balls_punched",
    "high_ball_stop_pct", "sweeper_actions_outside_box",
    "sweeper_outside_box_p90", "sweeper_claim_pct",
]


def load_raw_keeper_csv(path) -> pd.DataFrame:
    """
    Read a CSV produced by `fetch_fbref_gk_2024_25.py`, honouring its real
    two-row header (group + metric, e.g. "Playing Time" / "Min") and the
    (league, season, team, player) index soccerdata writes.

    A plain `header=0` turns this into "Unnamed: N" columns.

    The "Save%" column appears twice in the file (once under
    "Performance", the save percentage; once under "Penalty Kicks", the
    share of penalties saved) -- renamed here to "Save%" and "PK_Save%".
    """
    df = pd.read_csv(path, header=[0, 1], index_col=[0, 1, 2, 3])

    columns = []
    for group, metric in df.columns:
        if not metric or str(metric).startswith("Unnamed"):
            columns.append(group)
        elif metric == "Save%" and group == "Penalty Kicks":
            columns.append("PK_Save%")
        else:
            columns.append(metric)
    df.columns = columns

    df.index.names = ["league", "season", "team", "player"]
    return df.reset_index()


def load_all_raw_keeper_csvs(directory) -> pd.DataFrame:
    """Read and concatenate the 5 big-league CSVs in `directory`."""
    directory = Path(directory)
    frames = [load_raw_keeper_csv(directory / name) for name in RAW_CSV_FILES]
    return pd.concat(frames, ignore_index=True)


def aggregate_multi_club_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    Merge into one the rows of a player who changed club during 2024/25.
    FBref's `keeper` table has no combined row for these cases (real cases
    in the data: Brice Samba, Lens -> Rennes, Ligue 1; Elia Caprile and
    Simone Scuffet, Cagliari <-> Napoli, Serie A).

    Approach:
    - sum the raw totals in `_SUMMABLE_COLUMNS`;
    - do NOT sum or average `Save%`/`PK_Save%` -- they are recalculated
      afterwards (see `_recompute_save_pct`), because the average of two
      percentages from different samples is not the combined percentage;
    - `team` becomes "Multiple clubs", for human reading only -- it is
      never used as a key anywhere in this pipeline.

    A player with one row in the season passes through unchanged (group
    of size 1).
    """
    df = df.copy()
    df["_n_teams"] = df.groupby(["league", "season", "player"])["team"].transform("nunique")

    single = df[df["_n_teams"] <= 1].drop(columns="_n_teams")

    multi = df[df["_n_teams"] > 1].drop(columns="_n_teams")
    if multi.empty:
        return single.reset_index(drop=True)

    grouped = multi.groupby(["league", "season", "player"], as_index=False)
    summed = grouped[_SUMMABLE_COLUMNS].sum()
    summed["team"] = "Multiple clubs"

    # Identity columns that make no sense to sum (nation/pos/age/born) --
    # keep the first value seen, so the column is not lost. Of these, only
    # `born` is used downstream (by the player alias rules).
    passthrough_cols = [c for c in multi.columns if c not in _SUMMABLE_COLUMNS and c not in ("league", "season", "player", "team")]
    first_values = grouped[passthrough_cols].first()
    aggregated = summed.merge(first_values, on=["league", "season", "player"])

    aggregated = _recompute_save_pct(aggregated)

    return pd.concat([single, aggregated], ignore_index=True, sort=False)


def _recompute_save_pct(df: pd.DataFrame) -> pd.DataFrame:
    """
    Recalculate `Save%` from the summed `Saves`/`SoTA` -- only for combined
    rows (see aggregate_multi_club_rows). The real data confirms Saves ==
    SoTA - GA (e.g. Raya: SoTA=120, Saves=86, GA=34), so Saves/SoTA*100 is
    the same formula FBref uses per row, applied to the summed totals.

    `None` when the summed SoTA is 0 -- never 0%, for the same reason
    metrics.py never turns "no shots on target" into "0% saves" (see
    shot_stopping_metrics).
    """
    df = df.copy()
    df["Save%"] = df.apply(
        lambda row: (row["Saves"] / row["SoTA"] * 100) if row["SoTA"] > 0 else None,
        axis=1,
    )
    return df


def _shots_faced_p90(shots_faced, minutes):
    if minutes is None or minutes <= 0:
        return None
    return shots_faced / minutes * 90


def fbref_row_to_gk_performance(row: pd.Series) -> dict:
    """
    Convert a combined row (see `aggregate_multi_club_rows`) into exactly
    the `GKPerformance` columns this source can fill, plus
    `player`/`competition_id`/`season_id` (key) and `source`.

    Sweeping/Distribution fields are always `None`
    (`_NEVER_AVAILABLE_FIELDS`) -- they are not in FBref's basic `keeper`
    table (see the module docstring).
    """
    league = row["league"]
    if league not in FBREF_COMPETITIONS:
        raise ValueError(f"Unknown FBref league: {league!r} -- check FBREF_COMPETITIONS.")
    competition_id, _ = FBREF_COMPETITIONS[league]

    minutes = float(row["Min"])
    shots_faced = float(row["SoTA"])
    save_pct = row["Save%"]
    save_pct = None if pd.isna(save_pct) else float(save_pct)

    record = {
        "player": row["player"],
        "competition_id": competition_id,
        "season_id": FBREF_SEASON_ID,
        "source": SOURCE,
        "minutes": minutes,
        "shots_faced": shots_faced,
        "shots_saved": float(row["Saves"]),
        "goals_conceded": float(row["GA"]),
        "save_pct": save_pct,
        "shots_faced_p90": _shots_faced_p90(shots_faced, minutes),
    }
    for field in _NEVER_AVAILABLE_FIELDS:
        record[field] = None

    return record


def build_fbref_table(directory) -> pd.DataFrame:
    """
    Full pipeline (but no database I/O): read the 5 CSVs in `directory`,
    combine multi-club players, map to the `gk_performances` schema, and
    return a table indexed by (player, competition_id, season_id) -- the
    same shape `build_scouting_table(..., context_columns=...)` produces
    for StatsBomb, so `db.ingest.table_to_records` can be reused unchanged.
    """
    raw = load_all_raw_keeper_csvs(directory)
    aggregated = aggregate_multi_club_rows(raw)

    records = [fbref_row_to_gk_performance(row) for _, row in aggregated.iterrows()]
    table = pd.DataFrame.from_records(records)
    table = table.rename(columns={"player": "player"}).set_index(["player", "competition_id", "season_id"])

    return table[GK_PERFORMANCE_COLUMNS]
