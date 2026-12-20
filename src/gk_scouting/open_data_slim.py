"""
gk_scouting.open_data_slim
--------------------------

Reads StatsBomb Open Data match files straight from GitHub and keeps only
the events the goalkeeper metrics need, flattened with the same column
names statsbombpy produces (so the functions in metrics.py work on them
unchanged):

    Starting XI, Substitution, cards, Goal Keeper, Shot, passes that are
    crosses or high passes, and every event of a player in the Goalkeeper
    position (needed to spot a substitute keeper who never made a save,
    and for distribution).

A full match file is 3-4 MB; the slim extract is a few KB, so the extracts
are cached on disk (data/cache/statsbomb_slim/) and a rebuild does not
download again.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
HEADERS = {"User-Agent": "goalkeeper-scouting-portfolio/1.0"}
CACHE = Path("data/cache/statsbomb_slim_v2")

KEEP_TYPES = {"Starting XI", "Substitution", "Goal Keeper", "Shot", "Foul Committed", "Bad Behaviour"}


def _get_json(url):
    for attempt in range(4):
        try:
            response = requests.get(url, headers=HEADERS, timeout=60)
            response.raise_for_status()
            return response.json()
        except Exception:
            if attempt == 3:
                raise


def _name(value):
    return (value or {}).get("name") if isinstance(value, dict) else None


def _slim_event(event, match_id):
    kind = _name(event.get("type"))
    row = {
        "id": event.get("id"),
        "match_id": match_id,
        "type": kind,
        "period": event.get("period"),
        "minute": event.get("minute"),
        "team": _name(event.get("team")),
        "player": _name(event.get("player")),
        "position": _name(event.get("position")),
        "location": event.get("location"),
        "related_events": event.get("related_events") or [],
    }

    if kind == "Starting XI":
        row["tactics"] = event.get("tactics")
    elif kind == "Substitution":
        row["substitution_replacement"] = _name((event.get("substitution") or {}).get("replacement"))
    elif kind == "Foul Committed":
        row["foul_committed_card"] = _name((event.get("foul_committed") or {}).get("card"))
    elif kind == "Bad Behaviour":
        row["bad_behaviour_card"] = _name((event.get("bad_behaviour") or {}).get("card"))
    elif kind == "Goal Keeper":
        gk = event.get("goalkeeper") or {}
        row["goalkeeper_type"] = _name(gk.get("type"))
        row["goalkeeper_outcome"] = _name(gk.get("outcome"))
    elif kind == "Shot":
        shot = event.get("shot") or {}
        row["shot_statsbomb_xg"] = shot.get("statsbomb_xg")
        row["shot_type"] = _name(shot.get("type"))
    elif kind == "Pass":
        p = event.get("pass") or {}
        row["pass_cross"] = True if p.get("cross") else None
        row["pass_height"] = _name(p.get("height"))
        row["pass_type"] = _name(p.get("type"))
        row["pass_end_location"] = p.get("end_location")
        row["pass_outcome"] = _name(p.get("outcome"))
        row["pass_length"] = p.get("length")
    return row


def _keep(event):
    kind = _name(event.get("type"))
    if kind in KEEP_TYPES:
        return True
    if _name(event.get("position")) == "Goalkeeper":
        return True
    if kind == "Pass":
        p = event.get("pass") or {}
        return bool(p.get("cross")) or _name(p.get("height")) == "High Pass"
    return False


def match_slim_events(match_id):
    path = CACHE / f"{match_id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    events = _get_json(f"{BASE}/events/{match_id}.json")
    rows = [_slim_event(e, match_id) for e in events if _keep(e)]

    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def context_slim_events(competition_id, season_id, workers=12) -> pd.DataFrame:
    """Slim events of every match of one competition/season."""
    matches = _get_json(f"{BASE}/matches/{competition_id}/{season_id}.json")
    ids = [m["match_id"] for m in matches]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        per_match = list(pool.map(match_slim_events, ids))

    frame = pd.DataFrame([row for rows in per_match for row in rows])
    frame["competition_id"] = competition_id
    frame["season_id"] = season_id
    return frame
