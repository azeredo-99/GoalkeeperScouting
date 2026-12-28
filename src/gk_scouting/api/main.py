"""
FastAPI app behind the React frontend.

Reuses the existing logic -- recalculates nothing:

    load_gk_performances()   -- gk_scouting.db.repository
    search_by_name / filter_candidates / enrich_with_market
                              -- gk_scouting.discovery
    build_comparison_table   -- gk_scouting.comparison
    build_similarity_rows    -- gk_scouting.similarity_view
    build_benchmark          -- gk_scouting.benchmarking
    find_similar_goalkeepers / explain_similarity / normalise_dimension_weights
                              -- gk_scouting.similarity_engine

Data is loaded once, on first use: the full `performances` plus `table`,
collapsed to one row per player for the similarity engine, which needs a
unique index.
"""

import math
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from statsbombpy import sb

from gk_scouting.db.repository import load_gk_performances
from gk_scouting.market_data import calculate_age, format_market_value, get_goalkeepers, season_reference_date
from gk_scouting.player_matching import create_name_index, match_players
from gk_scouting.player_identity import ALIAS_COLUMNS, apply_aliases
from gk_scouting.discovery import (
    available_competitions,
    available_seasons,
    enrich_with_market,
    filter_candidates,
    search_by_name,
)
from gk_scouting.benchmarking import DEFAULT_MIN_MINUTES, build_benchmark
from gk_scouting.metrics import save_pct_interval
from gk_scouting.comparison import build_comparison_table
from gk_scouting.data_coverage import build_coverage
from gk_scouting.fbref_mapping import FBREF_COMPETITIONS, FBREF_SEASON_ID, FBREF_SEASON_NAME
from gk_scouting.presentation import player_context_rows
from gk_scouting.units import distances_in_metres
from gk_scouting.scouting_profiles import (
    DEFAULT_PROFILES,
    PREFERENCE_METRICS,
    ScoutingProfile,
    get_profile,
    parse_custom_profile,
)
from gk_scouting.scouting_match import ScoutingMatchResult, match_player_to_profile
from gk_scouting.similarity_engine import (
    STYLE_FEATURES,
    default_min_minutes,
    explain_similarity,
    find_similar_goalkeepers,
)
from gk_scouting.similarity_view import build_similarity_rows, reference_context

app = FastAPI(title="Goalkeeper Scouting API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local development only; the demo serves the frontend itself
    allow_methods=["GET"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Data loaded once
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _load_aliases() -> pd.DataFrame:
    """data/demo/player_aliases.csv next to the snapshot (see player_identity)."""
    path = Path(__file__).resolve().parents[3] / "data" / "demo" / "player_aliases.csv"
    if not path.exists():
        return pd.DataFrame(columns=ALIAS_COLUMNS)
    return pd.read_csv(path)


@lru_cache(maxsize=1)
def _state():
    """
    (performances, table, market_lookup), built once per process.

    The cache is what keeps every request fast: building this reads the
    database, parses the Transfermarkt file and matches every name. Callers
    must treat the result as read-only.
    """
    # One goalkeeper, one name: FBref and StatsBomb spellings of the same
    # player are merged under the FBref name (see player_identity). The
    # name the source used stays in `source_name`.
    # Distances are stored in yards (StatsBomb pitch units) and shown in metres.
    performances = distances_in_metres(apply_aliases(load_gk_performances(), _load_aliases()))

    market_df = get_goalkeepers()
    market_df = create_name_index(market_df)

    # Market data is matched on every name a player is listed under, and
    # kept under his display name: "David Raya Martin" cannot be matched
    # safely, "David Raya" can.
    matches = match_players(performances["source_name"].unique(), market_df).set_index("statsbomb_name")
    market_lookup = {}
    for display, source in (
        performances[["player_name", "source_name"]].drop_duplicates().itertuples(index=False)
    ):
        if display in market_lookup or source not in matches.index:
            continue
        row = matches.loc[source]
        if row["match_status"] == "matched":
            row = row.copy()
            row["statsbomb_name"] = source
            market_lookup[display] = row

    table = (
        performances.sort_values("minutes", ascending=False)
        .drop_duplicates(subset="player_name", keep="first")
        .set_index("player_name")
    )
    table.index.name = "player"

    return performances, table, market_lookup


_COMPETITIONS_FILE = Path(__file__).resolve().parents[3] / "data" / "demo" / "competitions.csv"


def _names_from(competitions: pd.DataFrame) -> dict:
    return {
        (int(row["competition_id"]), int(row["season_id"])): (row["competition_name"], row["season_name"])
        for _, row in competitions.iterrows()
    }


@lru_cache(maxsize=1)
def _competition_names() -> dict:
    """
    (competition_id, season_id) -> (competition_name, season_name).

    Never made up. StatsBomb names come from the snapshot in
    data/demo/competitions.csv and the synthetic IDs of the FBref 2024/25
    leagues from `fbref_mapping.FBREF_COMPETITIONS`. The live StatsBomb
    catalogue is only fetched when the data has a context the snapshot does
    not know (e.g. a newly ingested competition), so the app does not
    depend on the network to start. If that fetch fails, those contexts
    show as "Unnamed competition", with no age.
    """
    lookup = {
        (competition_id, FBREF_SEASON_ID): (name, FBREF_SEASON_NAME)
        for competition_id, name in FBREF_COMPETITIONS.values()
    }
    if _COMPETITIONS_FILE.exists():
        lookup.update(_names_from(pd.read_csv(_COMPETITIONS_FILE, dtype={"season_name": str})))

    performances, _, _ = _state()
    contexts = set(
        performances[["competition_id", "season_id"]].drop_duplicates().itertuples(index=False, name=None)
    )
    if contexts <= lookup.keys():
        return lookup

    try:
        catalogue = _names_from(sb.competitions())
    except Exception as exc:  # noqa: BLE001
        print(f"StatsBomb catalogue unavailable, some competitions stay unnamed: {exc}")
        return lookup
    return catalogue | lookup


@lru_cache(maxsize=1)
def _season_reference_dates() -> dict:
    """
    (competition_id, season_id) -> the season's reference date (see
    market_data.season_reference_date), for every known competition --
    used by enrich_with_market so "age" is always the age in that season,
    never today's age.
    """
    return {
        key: season_reference_date(season_name)
        for key, (_competition_name, season_name) in _competition_names().items()
    }


def _context_names(competition_id: int, season_id: int) -> tuple:
    names = _competition_names().get((competition_id, season_id))
    if names is None:
        return ("Unnamed competition", "Unnamed season")
    return names


def _age_in_season(market, competition_id: int, season_id: int):
    """Age in that season, or None if the player or the season is unknown."""
    as_of = _season_reference_dates().get((competition_id, season_id))
    if market is None or as_of is None:
        return None
    return calculate_age(market.get("date_of_birth"), as_of=as_of)


def _save_pct_range(row):
    """90% range for save % (see metrics.save_pct_interval), or None."""
    low, high = save_pct_interval(_clean(row.get("shots_saved")), _clean(row.get("goals_conceded")))
    return None if low is None else [low, high]


def _clean(value):
    """NaN/None -> None for clean JSON (never 0)."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
        if isinstance(value, float) and math.isnan(value):
            return None
    return value


def _identity(player_name: str, market_lookup: dict) -> dict:
    """
    Player-level identity -- never includes age. A player can have several
    performance rows (different competitions/seasons); "age" only means
    something tied to ONE of those seasons (see
    calculate_age/season_reference_date), never as a single player-level
    value. Each context's age is in `_row_to_dict`.
    """
    market = market_lookup.get(player_name)
    if market is None:
        return {
            "playerName": player_name,
            "club": None,
            "marketValueEur": None,
            "highestMarketValueEur": None,
        }
    return {
        "playerName": player_name,
        "club": _clean(market.get("current_club_name")),
        "marketValueEur": _clean(market.get("market_value_in_eur")),
        "highestMarketValueEur": _clean(market.get("highest_market_value_in_eur")),
    }


def _metrics_dict(row: pd.Series) -> dict:
    """
    The three categories used across the product (Shot Stopping/Sweeping/
    Distribution), from the columns already in `row` -- no new calculation.
    Split out of `_row_to_dict` so Similarity can reuse it: it needs the
    same raw values to group its explanation by dimension without
    inventing a sub-score.
    """
    return {
        "shotStopping": {
            "savePct": _clean(row.get("save_pct")),
            "savePctRange": _save_pct_range(row),
            "shotsFaced": _clean(row.get("shots_faced")),
            "shotsSaved": _clean(row.get("shots_saved")),
            "goalsConceded": _clean(row.get("goals_conceded")),
            "shotsFacedP90": _clean(row.get("shots_faced_p90")),
            "expectedGoalsConceded": _clean(row.get("expected_goals_conceded")),
            "goalsPrevented": _clean(row.get("goals_prevented")),
            "goalsPreventedP90": _clean(row.get("goals_prevented_p90")),
        },
        "sweeping": {
            "sweeperActions": _clean(row.get("sweeper_actions")),
            "sweeperActionsP90": _clean(row.get("sweeper_actions_p90")),
            "avgDistanceFromGoal": _clean(row.get("avg_distance_from_goal")),
            "actionsOutsideBox": _clean(row.get("sweeper_actions_outside_box")),
            "outsideBoxP90": _clean(row.get("sweeper_outside_box_p90")),
            "claimPct": _clean(row.get("sweeper_claim_pct")),
            "maxDistanceFromGoal": _clean(row.get("max_distance_from_goal")),
        },
        "area": {
            "highBallsFaced": _clean(row.get("high_balls_faced")),
            "highBallsClaimed": _clean(row.get("high_balls_claimed")),
            "highBallsPunched": _clean(row.get("high_balls_punched")),
            "highBallStopPct": _clean(row.get("high_ball_stop_pct")),
        },
        "distribution": {
            "passSuccessPct": _clean(row.get("pass_success_pct")),
            "totalPasses": _clean(row.get("total_passes")),
            "avgPassLength": _clean(row.get("avg_pass_length")),
            "longBallPct": _clean(row.get("long_ball_pct")),
        },
    }


def _match_input(row: pd.Series, market_lookup: dict) -> dict:
    """
    The dict `scouting_match.match_player_to_profile` expects -- the
    columns computed by metrics.py plus age/market value from the market
    lookup. No new value, no recalculation. Age is always the one in
    `row`'s season (competition_id/season_id), never today's -- see
    calculate_age/season_reference_date.
    """
    market = market_lookup.get(row["player_name"] if "player_name" in row else row.name)
    age = _age_in_season(market, int(row["competition_id"]), int(row["season_id"]))
    return {
        "save_pct": _clean(row.get("save_pct")),
        "sweeper_actions_p90": _clean(row.get("sweeper_actions_p90")),
        "avg_distance_from_goal": _clean(row.get("avg_distance_from_goal")),
        "pass_success_pct": _clean(row.get("pass_success_pct")),
        "long_ball_pct": _clean(row.get("long_ball_pct")),
        "age": age,
        "market_value_eur": _clean(market.get("market_value_in_eur")) if market is not None else None,
        "minutes": _clean(row.get("minutes")),
    }


def _profile_dict(profile: ScoutingProfile) -> dict:
    return {
        "id": profile.id,
        "name": profile.name,
        "description": profile.description,
        "preferences": [
            {
                "metric": pref.metric,
                "label": PREFERENCE_METRICS[pref.metric],
                "enabled": pref.enabled,
                "weight": pref.weight,
                "minimum": pref.minimum,
                "maximum": pref.maximum,
            }
            for pref in profile.preferences.values()
        ],
    }


def _match_result_dict(result: ScoutingMatchResult) -> dict:
    return {
        "profileId": result.profile_id,
        "profileName": result.profile_name,
        "matchedCount": result.matched_count,
        "unmetCount": result.unmet_count,
        "insufficientCount": result.insufficient_count,
        "matchScore": result.match_score,
        "evaluations": [
            {
                "metric": e.metric,
                "label": e.label,
                "status": e.status,
                "value": _clean(e.value),
                "minimum": e.minimum,
                "maximum": e.maximum,
                "weight": e.weight,
            }
            for e in result.evaluations
        ],
    }


def _row_to_dict(row: pd.Series, market_lookup: dict) -> dict:
    market = market_lookup.get(row["player_name"] if "player_name" in row else row.name)
    competition_id = int(row["competition_id"])
    season_id = int(row["season_id"])
    competition_name, season_name = _context_names(competition_id, season_id)
    return {
        "playerName": row.get("player_name", row.name),
        "competitionId": competition_id,
        "seasonId": season_id,
        "competitionName": competition_name,
        "seasonName": season_name,
        "minutes": _clean(row["minutes"]),
        "club": _clean(market.get("current_club_name")) if market is not None else None,
        "age": _age_in_season(market, competition_id, season_id),
        "marketValueEur": _clean(market.get("market_value_in_eur")) if market is not None else None,
        "metrics": _metrics_dict(row),
        # "statsbomb" (events) or "fbref" (aggregated statistics, 2024/25)
        # -- never left out, so the frontend can always show where a sample
        # comes from instead of presenting both sources as the same (see
        # fbref_mapping.py).
        "source": row.get("source", "statsbomb"),
        # The name this source uses, when it differs from the display name
        # (e.g. StatsBomb's "David de Gea Quintana" for "David de Gea").
        "sourceName": row.get("source_name") if row.get("source_name") not in (None, row.get("player_name", row.name)) else None,
    }


@lru_cache(maxsize=1)
def _discover_rows():
    """
    (enriched performances, response row for each of them), built once.

    Market data, ages and response rows never change while the process
    runs, and building them for all 619 rows took most of Discover's time.
    Read-only: Discover copies a row before adding a scouting match.
    """
    performances, _, market_lookup = _state()
    enriched = enrich_with_market(performances, market_lookup, _season_reference_dates())
    rows = {
        (row["player_name"], row["competition_id"], row["season_id"]): _row_to_dict(row, market_lookup)
        for _, row in enriched.iterrows()
    }
    return enriched, rows


# ---------------------------------------------------------------------------
# Competitions / Seasons
# ---------------------------------------------------------------------------

@app.get("/api/competitions")
def get_competitions():
    """Competitions actually present in the data, by real name (never the id)."""
    performances, _, _ = _state()
    names_by_competition: dict[int, str] = {}
    for (competition_id, _season_id), (competition_name, _season_name) in _competition_names().items():
        names_by_competition.setdefault(competition_id, competition_name)
    # The same league can come from both sources (Premier League 2015/16 from
    # StatsBomb, 2024/25 from FBref): the FBref entries say so, so the list
    # never shows two identical names.
    for competition_id, name in FBREF_COMPETITIONS.values():
        names_by_competition[competition_id] = f"{name} (FBref)"

    return {
        "competitions": [
            {"id": cid, "name": names_by_competition.get(cid, "Unnamed competition")}
            for cid in available_competitions(performances)
        ]
    }


@app.get("/api/seasons")
def get_seasons(competition_id: int | None = None):
    """Seasons actually present (limited to the competition, if given), by real name."""
    performances, _, _ = _state()
    season_ids = available_seasons(performances, competition_id)

    seasons = []
    for season_id in season_ids:
        if competition_id is not None:
            _, season_name = _context_names(competition_id, season_id)
        else:
            season_name = next(
                (name for (_cid, sid), (_cname, name) in _competition_names().items() if sid == season_id),
                "Unnamed season",
            )
        seasons.append({"id": season_id, "name": season_name})

    return {"seasons": seasons}


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

@app.get("/api/players/search")
def search_players(q: str = Query(..., min_length=1)):
    performances, _, market_lookup = _state()
    matches = search_by_name(performances, q)
    return {"results": [_row_to_dict(row, market_lookup) for _, row in matches.iterrows()]}


@app.get("/api/players/discover")
def discover_players(
    competition_id: int | None = None,
    season_id: int | None = None,
    min_minutes: float | None = None,
    max_age: float | None = None,
    max_market_value_eur: float | None = None,
    min_save_pct: float | None = None,
    min_sweeper_actions_p90: float | None = None,
    min_pass_success_pct: float | None = None,
    min_long_ball_pct: float | None = None,
    scouting_profile_id: str | None = None,
    custom_profile: str | None = None,
):
    _, _, market_lookup = _state()
    enriched, rows = _discover_rows()
    candidates = filter_candidates(
        enriched,
        competition_id=competition_id,
        season_id=season_id,
        min_minutes=min_minutes,
        max_age=max_age,
        max_market_value=max_market_value_eur,
        min_save_pct=min_save_pct,
        min_sweeper_actions_p90=min_sweeper_actions_p90,
        min_pass_success_pct=min_pass_success_pct,
        min_long_ball_pct=min_long_ball_pct,
    )

    # Scouting Match is opt-in and never replaces the default results or
    # order -- it only attaches `scoutingMatch` to each row when a valid
    # profile is requested explicitly. `custom_profile` (inline definition
    # the frontend sends from the scout's localStorage -- see
    # customScoutingProfiles.ts) takes priority over `scouting_profile_id`
    # when both arrive. An invalid or unknown profile is always an explicit
    # error (400/404) -- never a result without the profile passed off as
    # "no profile requested".
    if custom_profile:
        try:
            profile = parse_custom_profile(custom_profile)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif scouting_profile_id:
        profile = get_profile(scouting_profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail=f"Unknown scouting profile: '{scouting_profile_id}'")
    else:
        profile = None

    keys = candidates[["player_name", "competition_id", "season_id"]].itertuples(index=False, name=None)
    results = [rows[key] for key in keys]

    if profile is not None:
        results = [
            result
            | {
                "scoutingMatch": _match_result_dict(
                    match_player_to_profile(_match_input(row, market_lookup), profile)
                )
            }
            for result, (_, row) in zip(results, candidates.iterrows())
        ]

    # Already plain JSON values (see _clean): skips FastAPI's slow encoder.
    return JSONResponse({"results": results})


# ---------------------------------------------------------------------------
# Player Profile
# ---------------------------------------------------------------------------

@app.get("/api/players/{player_name}/performances")
def get_player_performances(player_name: str):
    performances, _, market_lookup = _state()
    rows = player_context_rows(performances, player_name)

    if rows.empty:
        raise HTTPException(status_code=404, detail="Player not found")

    return {
        "identity": _identity(player_name, market_lookup),
        "performances": [_row_to_dict(row, market_lookup) for _, row in rows.iterrows()],
    }


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------

@app.get("/api/players/{player_name}/benchmark")
def get_player_benchmark(
    player_name: str,
    competition_id: int,
    season_id: int,
    min_minutes: float | None = None,
):
    performances, _, _ = _state()
    result = build_benchmark(performances, player_name, competition_id, season_id, min_minutes)
    competition_name, season_name = _context_names(competition_id, season_id)

    return {
        "competitionName": competition_name,
        "seasonName": season_name,
        "minimumMinutes": result["minimumMinutes"],
        "totalPeerCount": result["totalPeerCount"],
        "playerMinutes": result["playerMinutes"],
        "available": result["available"],
        "metrics": [
            {
                "key": m["key"],
                "label": m["label"],
                "category": m["category"],
                "value": _clean(m["value"]),
                "percentile": _clean(m["percentile"]),
                "peerCount": m["peerCount"],
                "status": m["status"],
            }
            for m in result["metrics"]
        ],
    }


# ---------------------------------------------------------------------------
# Scouting Profiles / Scouting Match
# ---------------------------------------------------------------------------

@app.get("/api/scouting-profiles")
def list_scouting_profiles():
    """Built-in scouting profiles -- the scout's presets, not objective ratings."""
    return {"profiles": [_profile_dict(p) for p in DEFAULT_PROFILES]}


@app.get("/api/scouting-profiles/{profile_id}")
def get_scouting_profile(profile_id: str):
    profile = get_profile(profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Scouting profile not found")
    return _profile_dict(profile)


@app.get("/api/players/{player_name}/scouting-match")
def get_scouting_match(
    player_name: str,
    competition_id: int,
    season_id: int,
    profile_id: str | None = None,
    custom_profile: str | None = None,
):
    """
    PLAYER × PROFILE × CONTEXT -- never a stored value or one independent
    of profile/context. Re-evaluated on each request from the existing
    data. `custom_profile` (inline definition, see
    customScoutingProfiles.ts in the frontend) takes priority over
    `profile_id` -- same rule and same parser as discover_players.
    """
    performances, _, market_lookup = _state()

    if custom_profile:
        try:
            profile = parse_custom_profile(custom_profile)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif profile_id:
        profile = get_profile(profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail=f"Unknown scouting profile: '{profile_id}'")
    else:
        raise HTTPException(status_code=400, detail="profile_id or custom_profile is required")

    match = performances[
        (performances["player_name"] == player_name)
        & (performances["competition_id"] == competition_id)
        & (performances["season_id"] == season_id)
    ]
    if match.empty:
        raise HTTPException(status_code=404, detail="No performance for this player in this context")

    result = match_player_to_profile(_match_input(match.iloc[0], market_lookup), profile)
    return _match_result_dict(result)


# ---------------------------------------------------------------------------
# Data Coverage (internal)
# ---------------------------------------------------------------------------

@app.get("/api/data-coverage")
def get_data_coverage():
    """
    Internal coverage view per competition/season -- never a made-up
    number, only what is already in `gk_performances`.
    """
    performances, _, _ = _state()
    rows = build_coverage(performances)

    contexts = []
    for r in rows:
        competition_name, season_name = _context_names(r["competition_id"], r["season_id"])
        contexts.append(
            {
                "competitionId": r["competition_id"],
                "seasonId": r["season_id"],
                "competitionName": competition_name,
                "seasonName": season_name,
                "source": r["source"],
                "totalGoalkeepers": r["total_goalkeepers"],
                "benchmarkableGoalkeepers": r["benchmarkable_goalkeepers"],
                "minimumMinutes": r["min_minutes"],
                "status": r["status"],
            }
        )

    # Default for league seasons; each context carries its own threshold.
    return {"minimumMinutes": DEFAULT_MIN_MINUTES, "contexts": contexts}


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

@app.get("/api/comparison")
def get_comparison(selections: str = Query(..., description="name:competitionId:seasonId,...")):
    performances, _, market_lookup = _state()

    rows = []
    for chunk in selections.split(","):
        parts = chunk.rsplit(":", 2)
        if len(parts) != 3:
            raise HTTPException(status_code=400, detail=f"Invalid selection: {chunk}")
        name, competition_id, season_id = parts
        match = performances[
            (performances["player_name"] == name)
            & (performances["competition_id"] == int(competition_id))
            & (performances["season_id"] == int(season_id))
        ]
        if match.empty:
            raise HTTPException(status_code=404, detail=f"No performance for {chunk}")
        rows.append(match.iloc[0])

    if len(rows) < 2 or len(rows) > 4:
        raise HTTPException(status_code=400, detail="Comparison requires 2 to 4 players")

    table = build_comparison_table(rows)
    return {"players": [_row_to_dict(row, market_lookup) for _, row in table.reset_index().assign(player_name=table.index).iterrows()]}


# ---------------------------------------------------------------------------
# Similarity
# ---------------------------------------------------------------------------

@app.get("/api/similarity")
def get_similarity(
    target: str,
    w_shot_stopping: float = 30,
    w_distribution: float = 35,
    w_proactivity: float = 35,
    min_minutes: float | None = None,
    top_n: int = 5,
):
    performances, table, market_lookup = _state()

    if target not in table.index:
        raise HTTPException(status_code=404, detail="Reference player not eligible (insufficient minutes)")

    context = reference_context(table, target)
    threshold = min_minutes if min_minutes is not None else default_min_minutes(table["minutes"])

    try:
        similar = find_similar_goalkeepers(
            table,
            target,
            top_n=max(top_n * 5, 30),
            features=STYLE_FEATURES,
            min_minutes=int(threshold),
            dimension_weights={
                "Shot Stopping": w_shot_stopping,
                "Distribution": w_distribution,
                "Proactivity": w_proactivity,
            },
        )
    except ValueError as exc:
        # The engine's message is internal; the frontend shows `detail`
        # as is, so a message written for the scout is returned instead.
        raise HTTPException(
            status_code=400,
            detail=(
                "Not enough complete event data for this goalkeeper to compare "
                "playing style (FBref samples only include shot stopping)."
            ),
        ) from exc

    similar = similar.head(top_n)

    rows = build_similarity_rows(
        similar, table, target, market_lookup, explain_similarity, STYLE_FEATURES
    )

    target_competition_id = int(context["competition_id"])
    target_season_id = int(context["season_id"])
    target_competition_name, target_season_name = _context_names(target_competition_id, target_season_id)

    def _result_dict(r):
        competition_id = int(r["competition_id"])
        season_id = int(r["season_id"])
        competition_name, season_name = _context_names(competition_id, season_id)
        # `r["player_name"]` is guaranteed to be in `table` -- it is one of
        # the candidates returned by `find_similar_goalkeepers`, which only
        # works on rows in `table`. The raw values (save_pct,
        # sweeper_actions_p90, ...) are exactly those the algorithm used --
        # reused for display, never recalculated.
        candidate_metrics = _metrics_dict(table.loc[r["player_name"]])
        return {
            "rank": r["rank"],
            "playerName": r["player_name"],
            "competitionId": competition_id,
            "seasonId": season_id,
            "competitionName": competition_name,
            "seasonName": season_name,
            "minutes": _clean(r["minutes"]),
            "club": r["current_club_name"],
            "marketValueEur": _clean(r["market_value_in_eur"]),
            "similarityPct": round(r["similarity_pct"], 1),
            "explanation": r["explanation"],
            "metrics": candidate_metrics,
        }

    return {
        "target": _identity(target, market_lookup) | {
            "competitionId": target_competition_id,
            "seasonId": target_season_id,
            "competitionName": target_competition_name,
            "seasonName": target_season_name,
            "minutes": _clean(context["minutes"]),
            "metrics": _metrics_dict(context),
        },
        "results": [_result_dict(r) for r in rows],
    }


# ---------------------------------------------------------------------------
# Deploy (public demo): health check, warm-up and static frontend
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """Cheap response for Render's health check and the keep-alive."""
    return {"status": "ok"}


@app.on_event("startup")
def _warm_up():
    # Loads the data + Transfermarkt table at startup, so the first visitor
    # after a cold start does not pay that cost alone. A failure here does
    # not stop the startup -- the next request tries again.
    try:
        _discover_rows()  # loads _state() and the competition names too
    except Exception as exc:  # noqa: BLE001
        print(f"Aquecimento falhou (tenta-se no primeiro pedido): {exc}")


# In production (Docker image) the React build is in FRONTEND_DIST and is
# served by the API itself: one service, one URL, no CORS. Locally the
# variable is not set and the frontend keeps running on Vite.
_FRONTEND_DIST = os.environ.get("FRONTEND_DIST")

if _FRONTEND_DIST and os.path.isdir(_FRONTEND_DIST):
    app.mount(
        "/assets",
        StaticFiles(directory=os.path.join(_FRONTEND_DIST, "assets")),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        # Files at the build root (favicon, icons...) are served as they
        # are; any other route belongs to React Router -> index.html.
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        # Resolved first, so an encoded "../" can never reach a file outside
        # the build folder.
        root = Path(_FRONTEND_DIST).resolve()
        candidate = (root / full_path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(root / "index.html")
