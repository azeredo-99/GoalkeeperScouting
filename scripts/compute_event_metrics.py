"""
Fill the event-derived columns of the demo snapshot
(data/demo/gk_performances.csv) from raw StatsBomb Open Data:

    goals prevented   expected_goals_conceded, goals_prevented, goals_prevented_p90
    area dominance    high_balls_faced, high_balls_claimed, high_balls_punched, high_ball_stop_pct
    sweeper detail    sweeper_actions_outside_box, sweeper_outside_box_p90, sweeper_claim_pct

For every StatsBomb competition/season already in the snapshot it reads
slim event extracts (gk_scouting.open_data_slim, cached in
data/cache/statsbomb_slim_v2/) and runs the same build_scouting_table() the
ingestion pipeline uses.

Before writing, it checks that minutes, shots saved, goals conceded and
sweeper actions recomputed from those events and distribution match the
snapshot for every StatsBomb row. If anything differs, nothing is written.

Usage:
    python scripts/compute_event_metrics.py [--dry-run]
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gk_scouting.data_loader import build_gk_events, build_gk_passes, build_shots  # noqa: E402
from gk_scouting.metrics import CONTEXT_COLUMNS, build_scouting_table  # noqa: E402
from gk_scouting.open_data_slim import context_slim_events  # noqa: E402

SNAPSHOT = ROOT / "data" / "demo" / "gk_performances.csv"

NEW_COLUMNS = [
    "expected_goals_conceded", "goals_prevented", "goals_prevented_p90",
    "high_balls_faced", "high_balls_claimed", "high_balls_punched", "high_ball_stop_pct",
    "sweeper_actions_outside_box", "sweeper_outside_box_p90", "sweeper_claim_pct",
]

CHECKED_COLUMNS = [
    "minutes", "shots_saved", "goals_conceded", "sweeper_actions",
    "total_passes", "pass_success_pct", "long_ball_pct",
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    snapshot = pd.read_csv(SNAPSHOT)
    statsbomb = snapshot[snapshot["source"] == "statsbomb"]
    contexts = statsbomb[list(CONTEXT_COLUMNS)].drop_duplicates()

    tables = []
    for competition_id, season_id in contexts.itertuples(index=False):
        events = context_slim_events(int(competition_id), int(season_id))
        table = build_scouting_table(
            events,
            build_gk_events(events),
            build_gk_passes(events),
            context_columns=CONTEXT_COLUMNS,
            shots=build_shots(events),
        )
        tables.append(table.reset_index().rename(columns={"player": "player_name"}))
        print(f"{competition_id}/{season_id}: {events['match_id'].nunique()} matches")

    computed = pd.concat(tables, ignore_index=True)
    keys = ["player_name", *CONTEXT_COLUMNS]

    merged = statsbomb.merge(computed, on=keys, how="left", suffixes=("", "_new"))

    problems = []
    for column in CHECKED_COLUMNS:
        stored = pd.to_numeric(merged[column], errors="coerce").fillna(0).astype(float)
        recomputed = pd.to_numeric(merged[f"{column}_new"], errors="coerce").fillna(0).astype(float)
        bad = merged[~np.isclose(stored, recomputed)]
        for _, row in bad.iterrows():
            problems.append((row["player_name"], row["competition_id"], row["season_id"], column, row[column], row[f"{column}_new"]))

    if problems:
        print(f"\n{len(problems)} mismatches against the snapshot, nothing written:")
        for p in problems[:20]:
            print("  ", p)
        sys.exit(1)

    print(f"\n{', '.join(CHECKED_COLUMNS)} match the snapshot for all {len(statsbomb)} StatsBomb rows")

    new = computed[keys + [c for c in NEW_COLUMNS if c in computed.columns]]
    out = snapshot.drop(columns=[c for c in NEW_COLUMNS if c in snapshot.columns]).merge(new, on=keys, how="left")

    # FBref rows have no events: their new columns stay empty (NULL).
    out.loc[out["source"] != "statsbomb", NEW_COLUMNS] = np.nan

    for column in NEW_COLUMNS:
        filled = out.loc[out["source"] == "statsbomb", column].notna().sum()
        print(f"  {column}: {filled} rows")

    if args.dry_run:
        return

    out.to_csv(SNAPSHOT, index=False)
    print(f"written: {SNAPSHOT}")


if __name__ == "__main__":
    main()
