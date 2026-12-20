"""
gk_scouting.metrics
-------------------

Turns StatsBomb events into aggregated per-goalkeeper metrics.

Vectorised throughout: groupby instead of apply(axis=1) or Python loops.
"""

import numpy as np
import pandas as pd


OWN_GOAL_X = 0.0
OWN_GOAL_Y = 40.0

# `goalkeeper_type` values used in the shot-stopping metrics.
# See shot_stopping_metrics()'s docstring for the reason behind each one.
SAVE_TYPES = (
    "Shot Saved",
    "Shot Saved to Post",
)

GOAL_CONCEDED_TYPES = (
    "Goal Conceded",
)

# Shots that never required a save (off target, blocked, post, wayward).
NON_SAVE_SHOT_TYPES = (
    "Shot Faced",
)


# Columns that identify the competition/season in a multi-competition
# dataset (see download_extended_data.py). Passed to build_scouting_table()
# through `context_columns` so the same player is never aggregated across
# competitions or seasons.
CONTEXT_COLUMNS = ("competition_id", "season_id")


# ---------------------------------------------------------------------------
# Regulation clock
# ---------------------------------------------------------------------------
#
# In StatsBomb, `minute` RESTARTS at the regulation start of each period and
# then runs on through stoppage time. Checked in the dataset:
#
#     period 1 -> always starts at 0,   ends between 45 and 59
#     period 2 -> always starts at 45,  ends between 93 and 103
#     period 3 -> always starts at 90,  ends between 105 and 108
#     period 4 -> always starts at 105, ends between 121 and 124
#     period 5 -> penalty shoot-out
#
# So the minutes of consecutive periods OVERLAP: in one match period 1 ran
# from 0 to 59 and period 2 restarted at 45. That is why `max(minute)` did
# not work as match length.
#
# We count regulation minutes -- 90 in a normal match, 120 with extra time
# -- which is the Transfermarkt and FBref convention and the only one
# comparable across matches with different stoppage time.

PERIOD_STARTS = {1: 0, 2: 45, 3: 90, 4: 105}
PERIOD_ENDS = {1: 45, 2: 90, 3: 105, 4: 120}

SHOOTOUT_PERIOD = 5

# Cards that send a player off for good.
SENDING_OFF_CARDS = ("Red Card", "Second Yellow")

CARD_COLUMNS = ("foul_committed_card", "bad_behaviour_card")


def regulation_minute(period, minute) -> float:
    """
    Convert the event clock to the regulation clock.

    Stoppage time is absorbed by the end of the period: a substitution at
    minute 95 of period 2 counts as made at 90. Without this, a starter in
    a match with a lot of stoppage time would pile up more than 90 minutes
    and stop being comparable with a starter in another match.

    Raises ValueError for the penalty shoot-out period, which is not
    playing time.
    """

    period = int(period)

    if period not in PERIOD_STARTS:
        raise ValueError(
            f"Period {period} is not playing time "
            f"(valid periods: {sorted(PERIOD_STARTS)})."
        )

    return float(
        min(
            max(
                float(minute),
                PERIOD_STARTS[period],
            ),
            PERIOD_ENDS[period],
        )
    )


def match_regulation_duration(
    events: pd.DataFrame,
) -> pd.Series:
    """
    Regulation length of each match: 90, or 120 with extra time.

    The penalty shoot-out period is ignored -- it is not playing time.
    """

    in_play = events[
        events["period"] != SHOOTOUT_PERIOD
    ]

    if in_play.empty:
        return pd.Series(dtype=float, name="duration")

    last_period = (
        in_play
        .groupby("match_id", sort=False)["period"]
        .max()
    )

    return (
        last_period
        .map(PERIOD_ENDS)
        .astype(float)
        .rename("duration")
    )


def starting_lineups(
    events: pd.DataFrame,
) -> pd.DataFrame:
    """
    Extract the starting line-ups from the `Starting XI` events.

    Each match has one `Starting XI` per team, and `tactics.lineup` lists
    exactly the 11 starters with each one's position.

    Does not use `Tactical Shift`, which also carries a `lineup` but
    describes a tactical change during the match, not who started.
    """

    if "tactics" not in events.columns:
        return pd.DataFrame(columns=["match_id", "player", "position"])

    starting = events[
        events["type"] == "Starting XI"
    ]

    rows = []

    for match_id, tactics in zip(
        starting["match_id"],
        starting["tactics"],
    ):
        if not isinstance(tactics, dict):
            continue

        for entry in tactics.get("lineup") or []:
            player = (entry.get("player") or {}).get("name")

            if not player:
                continue

            rows.append(
                {
                    "match_id": match_id,
                    "player": player,
                    "position": (entry.get("position") or {}).get("name"),
                }
            )

    return pd.DataFrame(
        rows,
        columns=["match_id", "player", "position"],
    )


def matches_without_lineup(
    events: pd.DataFrame,
) -> list:
    """
    Matches without any `Starting XI` event.

    In those matches there is no way to know who started, so no player gets
    minutes and the match is left out of the metrics. There is no silent
    fallback to older logic: this function exists so the number of affected
    matches can be measured.
    """

    if events.empty:
        return []

    all_matches = set(events["match_id"].dropna().unique())

    lineup = starting_lineups(events)

    with_lineup = (
        set(lineup["match_id"].unique())
        if not lineup.empty
        else set()
    )

    return sorted(all_matches - with_lineup)


def _substitution_times(
    events: pd.DataFrame,
):
    """
    Regulation minute of exit and entry, per (match, player).

    Substitutions made during the penalty shoot-out are ignored: they
    happen after the match is over and do not change minutes played.
    """

    empty = pd.DataFrame(
        {
            "match_id": pd.Series(dtype="object"),
            "player": pd.Series(dtype="object"),
            "minute": pd.Series(dtype="float"),
        }
    )

    if "substitution_replacement" not in events.columns:
        return empty.copy(), empty.copy()

    subs = events[
        (events["type"] == "Substitution")
        & (events["period"] != SHOOTOUT_PERIOD)
    ].copy()

    if subs.empty:
        return empty.copy(), empty.copy()

    subs["clock"] = [
        regulation_minute(period, minute)
        for period, minute in zip(subs["period"], subs["minute"])
    ]

    off = (
        subs[["match_id", "player", "clock"]]
        .rename(columns={"clock": "minute"})
        .dropna(subset=["player"])
    )

    on = (
        subs[["match_id", "substitution_replacement", "clock"]]
        .rename(columns={"substitution_replacement": "player", "clock": "minute"})
        .dropna(subset=["player"])
    )

    # If a player has more than one record, keep the earliest.
    off = off.groupby(["match_id", "player"], as_index=False)["minute"].min()
    on = on.groupby(["match_id", "player"], as_index=False)["minute"].min()

    return off, on


def _sending_off_times(
    events: pd.DataFrame,
) -> pd.DataFrame:
    """
    Regulation minute at which each sent-off player left the pitch.

    `Player Off` events are NOT used: in the dataset they are all temporary
    exits (each one is followed by a `Player On`) and none involves a
    goalkeeper.
    """

    available = [
        column
        for column in CARD_COLUMNS
        if column in events.columns
    ]

    if not available:
        return pd.DataFrame(columns=["match_id", "player", "minute"])

    mask = None

    for column in available:
        column_mask = events[column].isin(SENDING_OFF_CARDS)
        mask = column_mask if mask is None else (mask | column_mask)

    # Some cards are shown during the penalty shoot-out. They change nobody's
    # playing time: the match is already over.
    sent_off = events[
        mask
        & (events["period"] != SHOOTOUT_PERIOD)
    ].copy()

    if sent_off.empty:
        return pd.DataFrame(columns=["match_id", "player", "minute"])

    sent_off["minute"] = [
        regulation_minute(period, minute)
        for period, minute in zip(sent_off["period"], sent_off["minute"])
    ]

    return (
        sent_off[["match_id", "player", "minute"]]
        .dropna(subset=["player"])
        .groupby(["match_id", "player"], as_index=False)["minute"]
        .min()
    )


def _goalkeepers_by_match(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
    lineup: pd.DataFrame,
) -> pd.DataFrame:
    """
    (match, player) pairs in which the player acted as goalkeeper.

    Combines three signals, because none alone covers every case:

        1. starter with position `Goalkeeper` in the `Starting XI`;
        2. any of his events with `position == "Goalkeeper"`;
        3. `Goal Keeper` events (via `gk_events`).

    Signals 2 and 3 cover both a substitute who comes on in goal and an
    outfield player who goes in goal after a sending-off.
    """

    frames = []

    if not lineup.empty:
        frames.append(
            lineup.loc[
                lineup["position"] == "Goalkeeper",
                ["match_id", "player"],
            ]
        )

    if "position" in events.columns:
        frames.append(
            events.loc[
                events["position"] == "Goalkeeper",
                ["match_id", "player"],
            ]
        )

    if not gk_events.empty and "match_id" in gk_events.columns:
        frames.append(gk_events[["match_id", "player"]])

    if not frames:
        return pd.DataFrame(columns=["match_id", "player"])

    return (
        pd.concat(frames, ignore_index=True)
        .dropna()
        .drop_duplicates()
        .reset_index(drop=True)
    )


def goalkeeper_minutes_by_match(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
) -> pd.DataFrame:
    """
    Regulation minutes of each goalkeeper in each match.

    Rule:

        entry   = 0 if starter, else the minute of the substitution he came on in
        exit    = the earliest of substitution, sending-off and end of match
        minutes = exit - entry

    A goalkeeper who is not in the starting XI and never came on does NOT
    appear in the result: recorded events do not prove he was on the pitch.
    The same applies to matches without a `Starting XI` (see
    `matches_without_lineup`).
    """

    columns = ["match_id", "player", "started", "on", "off", "minutes"]

    if events.empty:
        return pd.DataFrame(columns=columns)

    duration = match_regulation_duration(events)
    lineup = starting_lineups(events)
    keepers = _goalkeepers_by_match(events, gk_events, lineup)

    if keepers.empty:
        return pd.DataFrame(columns=columns)

    if lineup.empty:
        starters = pd.DataFrame(columns=["match_id", "player"])
    else:
        starters = lineup[["match_id", "player"]].drop_duplicates()

    starters = starters.assign(started=True)

    off, on = _substitution_times(events)
    sent_off = _sending_off_times(events)

    frame = (
        keepers
        .merge(starters, on=["match_id", "player"], how="left")
        .merge(on.rename(columns={"minute": "on"}), on=["match_id", "player"], how="left")
        .merge(off.rename(columns={"minute": "off"}), on=["match_id", "player"], how="left")
        .merge(
            sent_off.rename(columns={"minute": "sent_off"}),
            on=["match_id", "player"],
            how="left",
        )
    )

    frame["started"] = frame["started"].fillna(False).astype(bool)
    frame["duration"] = frame["match_id"].map(duration)

    # The merges above can produce `object` columns when the source is empty
    # (e.g. a dataset with no sending-offs). Without this conversion
    # `minutes` would inherit `object` and divisions by 90 would crash
    # instead of returning NaN.
    for column in ("on", "off", "sent_off", "duration"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    # No length (match with only a penalty shoot-out) means no playing time.
    frame = frame[frame["duration"].notna()]

    # Came on as a starter, or when brought on as a substitute.
    frame["start"] = np.where(frame["started"], 0.0, frame["on"])
    frame = frame[frame["start"].notna()]

    # Left at the earliest of substitution, sending-off and end of match.
    frame["end"] = frame[["off", "sent_off", "duration"]].min(axis=1)

    frame["minutes"] = (
        (frame["end"] - frame["start"])
        .clip(lower=0.0)
        .astype(float)
    )

    return frame[columns].reset_index(drop=True)


def _distance_to_goal_series(
    x: pd.Series,
    y: pd.Series,
) -> pd.Series:
    """Vectorised distance to the keeper's own goal."""

    x_num = pd.to_numeric(
        x,
        errors="coerce",
    )

    y_num = pd.to_numeric(
        y,
        errors="coerce",
    )

    return np.hypot(
        x_num - OWN_GOAL_X,
        y_num - OWN_GOAL_Y,
    )


def compute_minutes_played(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
) -> pd.Series:
    """
    Regulation minutes played by each goalkeeper.

    Sums, per player, the minutes from `goalkeeper_minutes_by_match()`,
    which come from the `Starting XI` and the substitutions.

    Replaces the earlier estimate, which gave the full match length to any
    goalkeeper with at least one event in that match -- and so gave 90
    minutes to a substitute who came on at 85.

    Goalkeepers who never came on do not appear in the result.
    """

    if events.empty or gk_events.empty:
        return pd.Series(
            dtype=float,
            name="minutes",
        )

    per_match = goalkeeper_minutes_by_match(
        events,
        gk_events,
    )

    if per_match.empty:
        return pd.Series(
            dtype=float,
            name="minutes",
        )

    return (
        per_match
        .groupby("player", sort=False)["minutes"]
        .sum()
        .rename("minutes")
    )


def sweeper_keeper_metrics(
    gk_events: pd.DataFrame,
) -> pd.DataFrame:
    """Sweeper-keeper metrics, without apply."""

    if gk_events.empty:
        return pd.DataFrame(
            columns=[
                "sweeper_actions",
                "avg_distance_from_goal",
                "max_distance_from_goal",
            ]
        )

    sweeper = gk_events[
        gk_events["goalkeeper_type"]
        == "Keeper Sweeper"
    ].copy()

    if sweeper.empty:

        return pd.DataFrame(
            columns=[
                "sweeper_actions",
                "avg_distance_from_goal",
                "max_distance_from_goal",
            ]
        )

    sweeper["distance_from_goal"] = (
        _distance_to_goal_series(
            sweeper["x"],
            sweeper["y"],
        )
    )

    return (
        sweeper
        .groupby(
            "player",
            sort=False,
        )
        .agg(
            sweeper_actions=(
                "player",
                "size",
            ),
            avg_distance_from_goal=(
                "distance_from_goal",
                "mean",
            ),
            max_distance_from_goal=(
                "distance_from_goal",
                "max",
            ),
        )
    )


def shot_stopping_metrics(
    gk_events: pd.DataFrame,
) -> pd.DataFrame:
    """
    Shot-stopping metrics.

    `goalkeeper_type` categories (checked in the dataset by linking each
    event to the matching shot's `shot_outcome` through `related_events`):

        Shot Saved             -> save from a shot on target
        Shot Saved to Post     -> save from a shot on target (onto the post)
        Goal Conceded          -> goal conceded
        Shot Faced             -> shot NOT on target, or blocked
                                  (Off T / Blocked / Post / Wayward)
        Shot Saved Off Target  -> save from a shot that was going wide
        Penalty Saved/Conceded -> penalties

    These categories are mutually exclusive: each shot produces at most one
    goalkeeper event (checked -- zero moments with more than one GK event
    at the same timestamp).

    Deliberate choices:

    * `Shot Faced` is NOT in the save percentage denominator. Those shots
      never required a save, so counting them would measure the opponent's
      aim, not the goalkeeper's ability.
    * `Shot Saved Off Target` is left out: the shot was going wide and
      would never have been a goal, so it is not a shot on target.
    * Penalties are left out. Most belong to shoot-outs, which by
      convention do not count towards save percentage.
    """

    if gk_events.empty:
        return pd.DataFrame(
            columns=[
                "shots_faced",
                "shots_saved",
                "goals_conceded",
                "save_pct",
            ]
        )

    type_series = gk_events[
        "goalkeeper_type"
    ]

    player_series = gk_events[
        "player"
    ]

    def _count(types):
        return (
            type_series.isin(types)
            .groupby(
                player_series,
                sort=False,
            )
            .sum()
        )

    shots_saved = _count(SAVE_TYPES)
    goals_conceded = _count(GOAL_CONCEDED_TYPES)
    shots_not_on_target = _count(NON_SAVE_SHOT_TYPES)

    df = pd.concat(
        [
            shots_saved.rename(
                "shots_saved"
            ),
            goals_conceded.rename(
                "goals_conceded"
            ),
            shots_not_on_target.rename(
                "shots_not_on_target"
            ),
        ],
        axis=1,
    ).fillna(0.0)

    # Shots on target = those the goalkeeper saved + those he conceded.
    # This is the right save percentage denominator.
    shots_on_target = (
        df["shots_saved"]
        + df["goals_conceded"]
    )

    # `shots_faced` = every shot faced, on target or not.
    df["shots_faced"] = (
        shots_on_target
        + df["shots_not_on_target"]
    )

    # With no shots on target the percentage is undefined (NaN), never 0 or
    # 100: a goalkeeper who faced no shots on target has no save
    # percentage, and treating that as 0% would wrongly penalise him in
    # comparisons.
    df["save_pct"] = np.where(
        shots_on_target > 0,
        (
            df["shots_saved"]
            / shots_on_target
            * 100
        ),
        np.nan,
    )

    return df[
        [
            "shots_faced",
            "shots_saved",
            "goals_conceded",
            "save_pct",
        ]
    ]


XG_COLUMNS = (
    "expected_goals_conceded",
    "goals_prevented",
)


def xg_faced_metrics(
    gk_events: pd.DataFrame,
    shots: pd.DataFrame,
) -> pd.DataFrame:
    """
    Expected goals conceded from on-target shots, and goals prevented.

    Each StatsBomb goalkeeper event of type `Shot Saved`, `Shot Saved to
    Post` or `Goal Conceded` lists the shot it answers in
    `related_events`. That link is used to read the shot's
    `shot_statsbomb_xg`. Checked on the World Cup 2022 data: every one of
    these events links to exactly one shot, and no shot links to two
    goalkeeper events. The shots are exactly the ones counted in
    `shot_stopping_metrics`: on target, penalties excluded.

    Calibration. StatsBomb xG is a pre-shot model fitted on all shots.
    On-target shots score far more often than their pre-shot xG says
    (on the World Cup 2022 data, almost every goalkeeper came out
    negative on a raw sum). So the xG of on-target shots is scaled by one
    factor per call:

        k = goals conceded from on-target shots / their total xG

    computed over all goalkeepers passed in. build_scouting_table() calls
    this once per competition/season, so k is per context, and

        expected_goals_conceded = k * sum of xG of the shots a keeper faced
        goals_prevented         = expected_goals_conceded - goals conceded

    goals_prevented is therefore "goals prevented compared with an
    average goalkeeper in this competition and season": it sums to zero
    over the context. A positive value is better than average. It still
    accounts for chance quality, which save % does not. It is not
    post-shot xG (PSxG): it does not know where in the goal the shot went.

    With no on-target shots, both values are NaN, never 0.
    `gk_events` needs `player`, `goalkeeper_type` and `related_events`;
    `shots` needs `id` and `shot_statsbomb_xg`.
    """

    empty = pd.DataFrame(columns=list(XG_COLUMNS))

    needed = {"player", "goalkeeper_type", "related_events"}

    if (
        gk_events.empty
        or shots is None
        or shots.empty
        or not needed.issubset(gk_events.columns)
    ):
        return empty

    on_target = gk_events[
        gk_events["goalkeeper_type"].isin(SAVE_TYPES + GOAL_CONCEDED_TYPES)
    ]

    if on_target.empty:
        return empty

    xg_by_shot = (
        shots[["id", "shot_statsbomb_xg"]]
        .dropna(subset=["id"])
        .drop_duplicates(subset="id")
        .set_index("id")["shot_statsbomb_xg"]
    )

    def _linked_xg(related):
        if not isinstance(related, (list, tuple, np.ndarray)):
            return np.nan
        for event_id in related:
            if event_id in xg_by_shot.index:
                return float(xg_by_shot[event_id])
        return np.nan

    frame = pd.DataFrame(
        {
            "player": on_target["player"].to_numpy(),
            "xg": [_linked_xg(r) for r in on_target["related_events"]],
            "is_goal": on_target["goalkeeper_type"]
            .isin(GOAL_CONCEDED_TYPES)
            .to_numpy(),
        }
    )

    linked = frame[frame["xg"].notna()]
    total_xg = linked["xg"].sum()

    if linked.empty or total_xg <= 0:
        return empty

    calibration = linked["is_goal"].sum() / total_xg

    grouped = frame.groupby("player", sort=False)

    # min_count=1: a player whose shots have no linked xG gets NaN, not 0.
    expected = grouped["xg"].sum(min_count=1) * calibration
    goals = grouped["is_goal"].sum()

    return pd.DataFrame(
        {
            "expected_goals_conceded": expected,
            "goals_prevented": expected - goals,
        }
    )


# ---------------------------------------------------------------------------
# Area dominance (high balls into the box) and sweeper detail
# ---------------------------------------------------------------------------

# StatsBomb penalty area, from the attacking team's point of view (pitch
# 120 x 80 yards, every event oriented left to right for its own team).
PENALTY_AREA_X = 102.0
PENALTY_AREA_Y = (18.0, 62.0)

# Goalkeeper actions that take a high ball out of play for the attack.
AREA_CLAIM_TYPES = ("Collected",)
AREA_PUNCH_TYPES = ("Punch",)

AREA_COLUMNS = (
    "high_balls_faced",
    "high_balls_claimed",
    "high_balls_punched",
    "high_ball_stop_pct",
)

SWEEPER_DETAIL_COLUMNS = (
    "sweeper_actions_outside_box",
    "sweeper_outside_box_p90",
    "sweeper_claim_pct",
)


def _xy(series: pd.Series):
    pairs = series.map(
        lambda v: v if isinstance(v, (list, tuple, np.ndarray)) and len(v) == 2 else (np.nan, np.nan)
    )
    return (
        pd.to_numeric(pairs.map(lambda v: v[0]), errors="coerce"),
        pd.to_numeric(pairs.map(lambda v: v[1]), errors="coerce"),
    )


def high_balls_into_box(events: pd.DataFrame) -> pd.DataFrame:
    """
    Crosses and high passes that end inside the opponent's penalty area.

    These are the balls a goalkeeper can come for. Checked on the World
    Cup 2022 data: of the 185 `Collected`/`Punch` goalkeeper events, every
    one with a linked pass answers a cross or a high pass, and almost all
    of those passes come from the other team. Set pieces (corners, free
    kicks) are included: they are where most claims happen. Penalty
    shoot-out events are excluded.
    """

    columns = ["id", "match_id", "team", "period", "minute"]

    needed = {"type", "pass_end_location", "team", "period", "minute"}
    if events.empty or not needed.issubset(events.columns):
        return pd.DataFrame(columns=columns)

    passes = events[
        (events["type"] == "Pass")
        & (events["period"] != SHOOTOUT_PERIOD)
    ]

    is_cross = (
        passes["pass_cross"].eq(True)
        if "pass_cross" in passes.columns
        else pd.Series(False, index=passes.index)
    )
    is_high = (
        passes["pass_height"].eq("High Pass")
        if "pass_height" in passes.columns
        else pd.Series(False, index=passes.index)
    )

    aerial = passes[is_cross | is_high]

    if aerial.empty:
        return pd.DataFrame(columns=columns)

    end_x, end_y = _xy(aerial["pass_end_location"])

    in_box = (
        (end_x >= PENALTY_AREA_X)
        & (end_y >= PENALTY_AREA_Y[0])
        & (end_y <= PENALTY_AREA_Y[1])
    )

    return aerial.loc[in_box, [c for c in columns if c in aerial.columns]].reset_index(drop=True)


def _keeper_intervals(events: pd.DataFrame, gk_events: pd.DataFrame) -> pd.DataFrame:
    """(match, keeper, team, start, end) in regulation minutes."""

    per_match = goalkeeper_minutes_by_match(events, gk_events)

    if per_match.empty:
        return pd.DataFrame(columns=["match_id", "player", "team", "start", "end"])

    per_match = per_match.copy()
    per_match["start"] = np.where(per_match["started"], 0.0, per_match["on"])
    per_match["end"] = per_match["start"] + per_match["minutes"]

    # The keeper's team in that match: the team on his own events.
    teams = (
        events.loc[events["player"].notna() & events["team"].notna(), ["match_id", "player", "team"]]
        .drop_duplicates(subset=["match_id", "player"])
    )

    return per_match.merge(teams, on=["match_id", "player"], how="left")[
        ["match_id", "player", "team", "start", "end"]
    ]


def area_dominance_metrics(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
) -> pd.DataFrame:
    """
    How often a goalkeeper takes high balls into his box out of the game.

        high_balls_faced   = opponent crosses/high passes ending in his
                             penalty area while he was on the pitch
        high_balls_claimed = his `Collected` events (catches), except
                             dropped ones (outcome `Fail`)
        high_balls_punched = his `Punch` events, except missed ones
        high_ball_stop_pct = (claimed + punched) / faced * 100

    Close to FBref's "crosses stopped %", but it also counts high balls
    that are not flagged as crosses (long free kicks, balls from deep),
    because the data shows keepers claim those as well. A keeper who
    faced no high balls into the box has no percentage (NaN), never 0.
    """

    empty = pd.DataFrame(columns=list(AREA_COLUMNS))

    balls = high_balls_into_box(events)
    if balls.empty or gk_events.empty:
        return empty

    intervals = _keeper_intervals(events, gk_events)
    if intervals.empty:
        return empty

    balls = balls.copy()
    balls["clock"] = [
        regulation_minute(period, minute)
        for period, minute in zip(balls["period"], balls["minute"])
    ]

    # Each ball is faced by the keeper of the OTHER team who was on the
    # pitch at that minute.
    joined = balls.merge(
        intervals.rename(columns={"team": "keeper_team"}),
        on="match_id",
        how="inner",
    )
    joined = joined[
        (joined["keeper_team"] != joined["team"])
        & (joined["clock"] >= joined["start"])
        & (joined["clock"] <= joined["end"])
    ]
    # A ball exactly at a substitution minute counts once, for the
    # keeper who was already on.
    joined = joined.sort_values("start").drop_duplicates(subset="id", keep="first")

    faced = joined.groupby("player", sort=False).size()

    types = gk_events["goalkeeper_type"]
    # A dropped catch or a missed punch (outcome `Fail`: 158 and 26 events
    # across the dataset) did not stop the ball, so it is not counted.
    outcome = (
        gk_events["goalkeeper_outcome"]
        if "goalkeeper_outcome" in gk_events.columns
        else pd.Series(None, index=gk_events.index)
    )
    succeeded = outcome.ne("Fail")
    claimed = (types.isin(AREA_CLAIM_TYPES) & succeeded).groupby(gk_events["player"], sort=False).sum()
    punched = (types.isin(AREA_PUNCH_TYPES) & succeeded).groupby(gk_events["player"], sort=False).sum()

    result = pd.DataFrame(
        {
            "high_balls_faced": faced,
            "high_balls_claimed": claimed,
            "high_balls_punched": punched,
        }
    )
    result = result[result["high_balls_faced"].notna()]
    result[["high_balls_claimed", "high_balls_punched"]] = (
        result[["high_balls_claimed", "high_balls_punched"]].fillna(0.0)
    )
    result["high_ball_stop_pct"] = np.where(
        result["high_balls_faced"] > 0,
        (result["high_balls_claimed"] + result["high_balls_punched"])
        / result["high_balls_faced"]
        * 100,
        np.nan,
    )

    return result[list(AREA_COLUMNS)]


def sweeper_detail_metrics(gk_events: pd.DataFrame) -> pd.DataFrame:
    """
    Where and how a goalkeeper sweeps.

        sweeper_actions_outside_box = `Keeper Sweeper` actions outside his
                                      own penalty area (the high-line
                                      signal: leaving the box to defend
                                      space behind the back line)
        sweeper_claim_pct           = share of sweeper actions where he
                                      kept the ball (`Claim`) rather than
                                      clearing it (`Clear`)

    There is no success rate. In StatsBomb Open Data every `Keeper
    Sweeper` event has the outcome `Claim` or `Clear` (3,501 of 3,501
    across the 13 contexts in this project): a keeper who comes
    out and loses the duel is not recorded as a sweeper action, so a
    "success %" would always be 100%. The p90 rate is added in
    _finalize_table, which knows the minutes.
    """

    empty = pd.DataFrame(columns=["sweeper_actions_outside_box", "sweeper_claim_pct"])

    if gk_events.empty or "goalkeeper_type" not in gk_events.columns:
        return empty

    sweeper = gk_events[gk_events["goalkeeper_type"] == "Keeper Sweeper"].copy()
    if sweeper.empty:
        return empty

    x = pd.to_numeric(sweeper["x"], errors="coerce")
    y = pd.to_numeric(sweeper["y"], errors="coerce")

    # Own penalty area: x <= 18, 18 <= y <= 62 (own goal at x = 0).
    sweeper["outside_box"] = (x > 18.0) | (y < 18.0) | (y > 62.0)

    outcome = sweeper.get("goalkeeper_outcome")
    sweeper["is_claim"] = (
        outcome.eq("Claim") if outcome is not None else False
    )

    grouped = sweeper.groupby("player", sort=False)

    return pd.DataFrame(
        {
            "sweeper_actions_outside_box": grouped["outside_box"].sum().astype(float),
            "sweeper_claim_pct": grouped["is_claim"].mean() * 100,
        }
    )


def save_pct_interval(saves, goals, z: float = 1.645):
    """
    90% Wilson interval for save %, as (low, high) in percent.

    Save % on 20 shots on target is a very rough number: 15/20 = 75% has a
    90% range of roughly 57-87%. Showing the range next to the value stops
    a small sample from reading like a precise one. (None, None) when
    there were no shots on target.
    """
    try:
        saves = float(saves)
        goals = float(goals)
    except (TypeError, ValueError):
        return None, None
    n = saves + goals
    if not np.isfinite(n) or n <= 0:
        return None, None
    p = saves / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return float(max(0.0, centre - half) * 100), float(min(1.0, centre + half) * 100)


def distribution_metrics(
    gk_passes: pd.DataFrame,
) -> pd.DataFrame:
    """Distribution metrics, without loops."""

    if gk_passes.empty:
        return pd.DataFrame(
            columns=[
                "total_passes",
                "pass_success_pct",
                "avg_pass_length",
                "long_ball_pct",
            ]
        )

    df = gk_passes.copy()

    outcome = df[
        "pass_outcome"
    ]

    df["is_success"] = (
        outcome.isna()
    )

    df["is_long"] = (
        pd.to_numeric(
            df["pass_length"],
            errors="coerce",
        )
        > 40
    )

    return (
        df
        .groupby(
            "player",
            sort=False,
        )
        .agg(
            total_passes=(
                "player",
                "size",
            ),
            pass_success_pct=(
                "is_success",
                "mean",
            ),
            avg_pass_length=(
                "pass_length",
                "mean",
            ),
            long_ball_pct=(
                "is_long",
                "mean",
            ),
        )
        .assign(
            pass_success_pct=lambda frame:
                frame["pass_success_pct"] * 100,
            long_ball_pct=lambda frame:
                frame["long_ball_pct"] * 100,
        )
    )


def _finalize_table(minutes, sweeper, shots, dist, xg=None, extra=()) -> pd.DataFrame:
    """
    Join the metric pieces into one table per player.

    Taken out of build_scouting_table() so it is reused both for the plain
    aggregate (one row per player) and for each competition/season slice,
    without duplicating the assembly or the p90 calculation.
    """

    parts = [minutes, sweeper, shots, dist]

    if xg is not None:
        parts.append(xg)

    parts.extend(extra)

    table = pd.concat(parts, axis=1)

    table.index.name = "player"

    table["sweeper_actions_p90"] = np.where(
        table["minutes"] > 0,
        (
            table["sweeper_actions"]
            / table["minutes"]
            * 90
        ),
        np.nan,
    )

    if "sweeper_actions_outside_box" in table.columns:
        table["sweeper_outside_box_p90"] = np.where(
            table["minutes"] > 0,
            table["sweeper_actions_outside_box"] / table["minutes"] * 90,
            np.nan,
        )

    if "goals_prevented" in table.columns:
        table["goals_prevented_p90"] = np.where(
            table["minutes"] > 0,
            table["goals_prevented"] / table["minutes"] * 90,
            np.nan,
        )

    table["shots_faced_p90"] = np.where(
        table["minutes"] > 0,
        (
            table["shots_faced"]
            / table["minutes"]
            * 90
        ),
        np.nan,
    )

    return table


def build_scouting_table(
    events: pd.DataFrame,
    gk_events: pd.DataFrame,
    gk_passes: pd.DataFrame,
    context_columns=None,
    shots: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Join every metric into one table per goalkeeper.

    By default (`context_columns=None`) there is one row per player,
    aggregating everything in `events`/`gk_events`/`gk_passes`. So in a
    dataset that covers several competitions or seasons, a goalkeeper in
    more than one gets a single row that MIXES the contexts -- the
    historical behaviour, kept on purpose.

    To avoid that mix, pass `context_columns` (e.g. `CONTEXT_COLUMNS`, that
    is `("competition_id", "season_id")`). The table then has a
    `(player, *context_columns)` `MultiIndex`, with one row per combination
    actually seen. The metric functions (`compute_minutes_played`,
    `sweeper_keeper_metrics`, `shot_stopping_metrics`,
    `distribution_metrics`) are unchanged: they are called once per slice
    of events filtered by `match_id`.

    If none of the `context_columns` exists in `events` (e.g.
    `events_full_wc2022.pkl`, which has no competition/season because it
    covers a single competition), this function explicitly falls back to
    the default -- it does NOT raise, and returns the usual table with a
    plain per-player index.

    `shots` is optional: the Shot events (`id`, `shot_statsbomb_xg`,
    `match_id`). When given, the table also has `xg_on_target_faced`,
    `goals_prevented` and `goals_prevented_p90` (see xg_faced_metrics).
    Without it, the table is exactly as before.
    """

    available_context = [
        column
        for column in (context_columns or [])
        if column in events.columns
    ]

    if not available_context:
        minutes = compute_minutes_played(events, gk_events)
        sweeper = sweeper_keeper_metrics(gk_events)
        shots_table = shot_stopping_metrics(gk_events)
        dist = distribution_metrics(gk_passes)
        xg = xg_faced_metrics(gk_events, shots) if shots is not None else None
        extra = (
            area_dominance_metrics(events, gk_events),
            sweeper_detail_metrics(gk_events),
        )

        table = _finalize_table(minutes, sweeper, shots_table, dist, xg, extra)

        return table.sort_values(
            "minutes",
            ascending=False,
        )

    # match_id identifies exactly one (competition_id, season_id) -- so the
    # source of truth for the context is always `events`, never
    # gk_events/gk_passes (which may come from an older loader without
    # those columns).
    match_context = (
        events[["match_id", *available_context]]
        .drop_duplicates(subset="match_id")
    )

    groups = (
        match_context
        .groupby(available_context, sort=False)["match_id"]
        .apply(list)
    )

    slices = []

    for combo, match_ids in groups.items():
        if not isinstance(combo, tuple):
            combo = (combo,)

        match_ids = set(match_ids)

        events_slice = events[events["match_id"].isin(match_ids)]
        gk_events_slice = gk_events[gk_events["match_id"].isin(match_ids)]
        gk_passes_slice = gk_passes[gk_passes["match_id"].isin(match_ids)]

        minutes = compute_minutes_played(events_slice, gk_events_slice)
        sweeper = sweeper_keeper_metrics(gk_events_slice)
        shots_table = shot_stopping_metrics(gk_events_slice)
        dist = distribution_metrics(gk_passes_slice)
        xg = None

        if shots is not None:
            shots_slice = shots[shots["match_id"].isin(match_ids)]
            xg = xg_faced_metrics(gk_events_slice, shots_slice)

        extra = (
            area_dominance_metrics(events_slice, gk_events_slice),
            sweeper_detail_metrics(gk_events_slice),
        )

        slice_table = _finalize_table(minutes, sweeper, shots_table, dist, xg, extra)

        if slice_table.empty:
            continue

        for column, value in zip(available_context, combo):
            slice_table[column] = value

        slices.append(slice_table)

    if not slices:
        empty_index = pd.MultiIndex.from_tuples(
            [],
            names=["player", *available_context],
        )
        return pd.DataFrame(index=empty_index)

    table = (
        pd.concat(slices, axis=0)
        .reset_index()
        .set_index(["player", *available_context])
    )

    return table.sort_values(
        "minutes",
        ascending=False,
    )