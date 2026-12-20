"""
Add goals-prevented columns to the demo snapshot (data/demo/gk_performances.csv).

For every StatsBomb competition/season already in the snapshot, this reads
the raw StatsBomb Open Data event files, keeps only Shot and Goal Keeper
events, and runs metrics.xg_faced_metrics() once per context.

Before writing anything it recomputes shots saved and goals conceded from
the same events and checks that they match the snapshot exactly, so the
new columns are known to describe the same shots as the existing ones.

Usage:
    python scripts/compute_xg_faced.py            # download + compute + write
    python scripts/compute_xg_faced.py --dry-run  # compute and check, no write

Downloaded per-match extracts are cached in data/cache/statsbomb_xg/.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gk_scouting.metrics import (  # noqa: E402
    GOAL_CONCEDED_TYPES,
    SAVE_TYPES,
    xg_faced_metrics,
)

BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
SNAPSHOT = Path("data/demo/gk_performances.csv")
CACHE = Path("data/cache/statsbomb_xg")
HEADERS = {"User-Agent": "goalkeeper-scouting-portfolio/1.0"}


def _get_json(url):
    for attempt in range(4):
        try:
            response = requests.get(url, headers=HEADERS, timeout=60)
            response.raise_for_status()
            return response.json()
        except Exception:
            if attempt == 3:
                raise


def match_extract(match_id):
    """Shot and Goal Keeper events of one match, cached as compact JSON."""
    path = CACHE / f"{match_id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    events = _get_json(f"{BASE}/events/{match_id}.json")
    shots, keepers = [], []

    for event in events:
        kind = (event.get("type") or {}).get("name")
        if kind == "Shot":
            shot = event.get("shot") or {}
            shots.append(
                {
                    "id": event["id"],
                    "match_id": match_id,
                    "shot_statsbomb_xg": shot.get("statsbomb_xg"),
                }
            )
        elif kind == "Goal Keeper":
            keepers.append(
                {
                    "match_id": match_id,
                    "player": (event.get("player") or {}).get("name"),
                    "goalkeeper_type": ((event.get("goalkeeper") or {}).get("type") or {}).get("name"),
                    "related_events": event.get("related_events") or [],
                }
            )

    data = {"shots": shots, "keepers": keepers}
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def context_frames(competition_id, season_id):
    matches = _get_json(f"{BASE}/matches/{competition_id}/{season_id}.json")
    ids = [m["match_id"] for m in matches]

    with ThreadPoolExecutor(max_workers=12) as pool:
        extracts = list(pool.map(match_extract, ids))

    shots = pd.DataFrame([s for e in extracts for s in e["shots"]])
    keepers = pd.DataFrame([k for e in extracts for k in e["keepers"]])
    return len(ids), shots, keepers


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    snapshot = pd.read_csv(SNAPSHOT)
    statsbomb = snapshot[snapshot["source"] == "statsbomb"]
    contexts = statsbomb[["competition_id", "season_id"]].drop_duplicates()

    results = []
    problems = []

    for competition_id, season_id in contexts.itertuples(index=False):
        n_matches, shots, keepers = context_frames(int(competition_id), int(season_id))
        print(f"{competition_id}/{season_id}: {n_matches} matches, {len(shots)} shots")

        xg = xg_faced_metrics(keepers, shots)

        check = pd.DataFrame(
            {
                "shots_saved": keepers["goalkeeper_type"].isin(SAVE_TYPES).groupby(keepers["player"]).sum(),
                "goals_conceded": keepers["goalkeeper_type"].isin(GOAL_CONCEDED_TYPES).groupby(keepers["player"]).sum(),
            }
        )

        rows = statsbomb[
            (statsbomb["competition_id"] == competition_id)
            & (statsbomb["season_id"] == season_id)
        ].set_index("player_name")

        for player, row in rows.iterrows():
            for column in ("shots_saved", "goals_conceded"):
                recomputed = check[column].get(player, 0)
                # The snapshot stores "no goalkeeper events" as NULL; the
                # recount gives 0 for the same keeper. Same fact.
                stored = 0 if pd.isna(row[column]) else row[column]
                if not np.isclose(recomputed, stored):
                    problems.append((competition_id, season_id, player, column, row[column], recomputed))

        xg = xg.reindex(rows.index)
        xg["competition_id"] = competition_id
        xg["season_id"] = season_id
        results.append(xg.reset_index().rename(columns={"index": "player_name", "player": "player_name"}))

    if problems:
        print(f"\n{len(problems)} mismatches against the snapshot, nothing written:")
        for p in problems[:20]:
            print("  ", p)
        sys.exit(1)

    print("\nshots saved and goals conceded match the snapshot for every StatsBomb row")

    new = pd.concat(results, ignore_index=True)
    out = snapshot.drop(
        columns=[c for c in ("expected_goals_conceded", "goals_prevented", "goals_prevented_p90") if c in snapshot],
    ).merge(new, on=["player_name", "competition_id", "season_id"], how="left")

    out["goals_prevented_p90"] = np.where(
        out["minutes"] > 0, out["goals_prevented"] / out["minutes"] * 90, np.nan
    )

    filled = out["goals_prevented"].notna().sum()
    print(f"goals prevented filled for {filled} of {len(statsbomb)} StatsBomb rows")

    if args.dry_run:
        return

    out.to_csv(SNAPSHOT, index=False)
    print(f"written: {SNAPSHOT}")


if __name__ == "__main__":
    main()
