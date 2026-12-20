"""
Build data/demo/player_aliases.csv: FBref <-> StatsBomb names that are the
same goalkeeper (rules in gk_scouting.player_identity).

Prints the pairs it accepted and the ones it refused, with the reason, so
the list can be reviewed before committing it.

Usage:
    python scripts/build_player_aliases.py
"""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gk_scouting.fbref_mapping import aggregate_multi_club_rows, load_all_raw_keeper_csvs  # noqa: E402
from gk_scouting.market_data import get_goalkeepers  # noqa: E402
from gk_scouting.player_identity import build_aliases  # noqa: E402
from gk_scouting.player_matching import create_name_index, match_players  # noqa: E402

SNAPSHOT = ROOT / "data" / "demo" / "gk_performances.csv"
OUTPUT = ROOT / "data" / "demo" / "player_aliases.csv"
FBREF_DIR = ROOT / "data" / "raw" / "fbref" / "2024-25"


def main():
    performances = pd.read_csv(SNAPSHOT)
    fbref_names = performances.loc[performances["source"] == "fbref", "player_name"].unique()
    statsbomb_names = performances.loc[performances["source"] == "statsbomb", "player_name"].unique()

    raw = aggregate_multi_club_rows(load_all_raw_keeper_csvs(FBREF_DIR))
    born = {
        row["player"]: int(row["born"])
        for _, row in raw.iterrows()
        if not pd.isna(row["born"])
    }

    market = match_players(performances["player_name"].unique(), create_name_index(get_goalkeepers()))
    aliases, rejected = build_aliases(fbref_names, statsbomb_names, market, born)

    print(f"\n{len(aliases)} aliases:")
    for _, a in aliases.iterrows():
        print(f"  {a['source_name']}  ->  {a['canonical_name']}   [{a['evidence']}]")
    print(f"\n{len(rejected)} refused:")
    for _, r in rejected.iterrows():
        print(f"  {r['fbref_name']}  /  {r['statsbomb_name']}: {r['reason']}")

    aliases.to_csv(OUTPUT, index=False)
    print(f"\nwritten: {OUTPUT}")


if __name__ == "__main__":
    main()
