"""
Scouting Match -- "how well does this goalkeeper fit this Scouting
Profile's preferences?"

This is NOT Similarity. Similarity (`similarity_engine.py`) answers "which
players are statistically like this one". Scouting Match answers "which
players fit what I am looking for" -- a different scouting question, kept
separate on purpose.

Design rule: a match is always PLAYER × PROFILE × CONTEXT. Never a
"player score" stored or computed apart from a profile and a sample. The
same player with a different profile or context can (and must be able
to) give a different result.

Pure, no I/O -- receives values already computed by metrics.py (through
the presentation layer), never recalculates them.
"""

from dataclasses import dataclass

from .scouting_profiles import PREFERENCE_METRICS, ScoutingProfile


@dataclass(frozen=True)
class PreferenceEvaluation:
    """
    Evaluation of one preference for one player.

    `status` is always one of these three, never a fourth:
    - "matched": the value exists and is within [minimum, maximum].
    - "unmet": the value exists but is outside the range.
    - "insufficient_data": the player has no value for this metric in
      this context -- NEVER treated as "unmet" (missing data is not poor
      performance).
    """

    metric: str
    label: str
    status: str
    value: float | None
    minimum: float | None
    maximum: float | None
    weight: float


@dataclass(frozen=True)
class ScoutingMatchResult:
    profile_id: str
    profile_name: str
    evaluations: tuple[PreferenceEvaluation, ...]
    matched_count: int
    unmet_count: int
    insufficient_count: int
    # Weighted share of preferences met, computed ONLY over preferences
    # with data (missing data is never penalised). `None` when no enabled
    # preference has data -- there is nothing to compute from, so no
    # number is made up. Secondary and explainable by construction (sum of
    # matched weights divided by the sum of evaluable weights) -- never a
    # "rating".
    match_score: float | None
    evaluated_weight: float
    total_weight: float


def match_player_to_profile(player, profile: ScoutingProfile) -> ScoutingMatchResult:
    """
    Evaluate `player` (a dict/Series with the keys of
    `scouting_profiles.PREFERENCE_METRICS` -- save_pct,
    sweeper_actions_p90, avg_distance_from_goal, pass_success_pct,
    long_ball_pct, age, market_value_eur, minutes) against the enabled
    preferences of `profile`.

    The context (competition/season/minutes) is already implied by
    `player`: the caller must pass the values of the RIGHT context (never
    an average across seasons) -- this function does not know or need to
    know where they came from.
    """
    evaluations: list[PreferenceEvaluation] = []
    matched = unmet = insufficient = 0
    evaluated_weight = 0.0
    total_weight = 0.0

    for pref in profile.enabled_preferences():
        total_weight += pref.weight
        raw = player.get(pref.metric) if hasattr(player, "get") else getattr(player, pref.metric, None)
        value = None if raw is None else float(raw)

        if value is None:
            status = "insufficient_data"
            insufficient += 1
        else:
            within_min = pref.minimum is None or value >= pref.minimum
            within_max = pref.maximum is None or value <= pref.maximum
            if within_min and within_max:
                status = "matched"
                matched += 1
            else:
                status = "unmet"
                unmet += 1
            evaluated_weight += pref.weight

        evaluations.append(
            PreferenceEvaluation(
                metric=pref.metric,
                label=PREFERENCE_METRICS[pref.metric],
                status=status,
                value=value,
                minimum=pref.minimum,
                maximum=pref.maximum,
                weight=pref.weight,
            )
        )

    if evaluated_weight > 0:
        matched_weight = sum(e.weight for e in evaluations if e.status == "matched")
        match_score = round((matched_weight / evaluated_weight) * 100, 1)
    else:
        match_score = None

    return ScoutingMatchResult(
        profile_id=profile.id,
        profile_name=profile.name,
        evaluations=tuple(evaluations),
        matched_count=matched,
        unmet_count=unmet,
        insufficient_count=insufficient,
        match_score=match_score,
        evaluated_weight=evaluated_weight,
        total_weight=total_weight,
    )
