"""
gk_scouting.data_loader
------------------------
Loads StatsBomb Open Data events and isolates what matters for goalkeeper
analysis (sweeper-keeper actions, saves, distribution).

Typical use:
    from gk_scouting.data_loader import load_competition_events, build_gk_events

    events = load_competition_events(competition_id=43, season_id=106)  # World Cup 2022
    gk_events = build_gk_events(events)
"""

import time
import warnings
import pandas as pd
from statsbombpy import sb

warnings.filterwarnings("ignore")

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 3


def _fetch_events_with_retry(match_id):
    """Download one match's events, retrying on network errors."""
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return sb.events(match_id=match_id)
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                print(f"  [attempt {attempt}/{MAX_RETRIES} failed for match {match_id}, "
                      f"retrying in {RETRY_DELAY_SECONDS}s...]")
                time.sleep(RETRY_DELAY_SECONDS)
    raise last_error


def load_competition_events(competition_id: int, season_id: int, match_ids=None) -> pd.DataFrame:
    """
    Download the events of every match in a competition/season.
    With `match_ids`, only those matches (faster for testing).
    Returns one DataFrame with every event; `match_id` is already added by
    the library.

    Matches that still fail after the retries are skipped (with a warning)
    instead of stopping the whole download.
    """
    matches = sb.matches(competition_id=competition_id, season_id=season_id)
    if match_ids is not None:
        matches = matches[matches["match_id"].isin(match_ids)]

    all_events = []
    failed = []
    total = len(matches)
    for i, (_, row) in enumerate(matches.iterrows(), start=1):
        print(f"[{i}/{total}] downloading match {row['match_id']} "
              f"({row['home_team']} x {row['away_team']})...")
        try:
            ev = _fetch_events_with_retry(row["match_id"])
            ev["home_team"] = row["home_team"]
            ev["away_team"] = row["away_team"]
            all_events.append(ev)
        except Exception as e:
            print(f"  [warning] gave up on match {row['match_id']} after {MAX_RETRIES} attempts: {e}")
            failed.append(row["match_id"])

    if not all_events:
        raise ConnectionError(
            "Could not download ANY match. This is almost always a network problem "
            "(firewall, antivirus, VPN or proxy blocking raw.githubusercontent.com). "
            "Try opening https://raw.githubusercontent.com/statsbomb/open-data/master/data/competitions.json "
            "in a browser -- if that fails too, the problem is the network, not the code."
        )
    if failed:
        print(f"\n[warning] {len(failed)} match(es) not included: {failed}")

    return pd.concat(all_events, ignore_index=True)


def _split_location(df: pd.DataFrame, col: str, x_name: str, y_name: str) -> pd.DataFrame:
    """Split a location column [x, y] (list) into two numeric columns."""
    coords = df[col].apply(lambda v: v if isinstance(v, list) and len(v) == 2 else [None, None])
    df[x_name] = coords.apply(lambda v: v[0])
    df[y_name] = coords.apply(lambda v: v[1])
    return df


def build_gk_events(events: pd.DataFrame) -> pd.DataFrame:
    """
    Filter the full events DataFrame down to goalkeeper events (type
    'Goal Keeper'), with coordinates split into x/y columns ready for
    charts.
    """
    gk = events[events["type"] == "Goal Keeper"].copy()
    gk = _split_location(gk, "location", "x", "y")
    if "goalkeeper_end_location" in gk.columns:
        gk = _split_location(gk, "goalkeeper_end_location", "end_x", "end_y")

    keep_cols = [
        "match_id", "player", "player_id", "team", "minute", "second",
        "x", "y", "end_x", "end_y",
        "goalkeeper_type", "goalkeeper_outcome",
        # Links each save/goal to its shot (see
        # metrics.xg_faced_metrics).
        "id", "related_events",
        "goalkeeper_technique", "goalkeeper_body_part", "goalkeeper_position",
        # Present only when the dataset covers several competitions/seasons
        # (see download_extended_data.py). Kept here so build_scouting_table()
        # can aggregate per context. Absent from single-competition datasets
        # (e.g. events_full_wc2022.pkl) -- hence the filter below.
        "competition_id", "season_id", "competition_name",
    ]
    keep_cols = [c for c in keep_cols if c in gk.columns]
    return gk[keep_cols].reset_index(drop=True)


def build_gk_passes(events: pd.DataFrame) -> pd.DataFrame:
    """
    Filter passes made by players in the goalkeeper position, to analyse
    build-up / distribution.
    """
    passes = events[(events["type"] == "Pass") & (events["position"] == "Goalkeeper")].copy()
    passes = _split_location(passes, "location", "x", "y")
    if "pass_end_location" in passes.columns:
        passes = _split_location(passes, "pass_end_location", "end_x", "end_y")

    keep_cols = [
        "match_id", "player", "player_id", "team", "minute",
        "x", "y", "end_x", "end_y",
        "pass_length", "pass_outcome", "pass_height",
        "pass_body_part", "pass_type",
        # See the matching note in build_gk_events().
        "competition_id", "season_id", "competition_name",
    ]
    keep_cols = [c for c in keep_cols if c in passes.columns]
    return passes[keep_cols].reset_index(drop=True)


def build_shots(events: pd.DataFrame) -> pd.DataFrame:
    """
    Shot events with their StatsBomb xG, for metrics.xg_faced_metrics().
    """
    shots = events[events["type"] == "Shot"].copy()
    keep_cols = [
        "id", "match_id", "team", "player", "period",
        "shot_statsbomb_xg", "shot_outcome", "shot_type",
        "competition_id", "season_id",
    ]
    keep_cols = [c for c in keep_cols if c in shots.columns]
    return shots[keep_cols].reset_index(drop=True)
