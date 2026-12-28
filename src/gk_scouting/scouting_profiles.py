"""
Scouting Profiles -- data model for "what this scout is looking for".

A Scouting Profile is NOT an objective rating of the player. It is a
scouting preset: a set of preferences (metric + weight + optional
minimum/maximum) the scout defines. `scouting_match.py` uses it to
evaluate ONE player × ONE context against ONE profile -- never the other
way round, never a "player score" apart from a profile.

Pure, no I/O, no FastAPI/pandas dependency -- testable on its own.
"""

import json
from dataclasses import dataclass, field


# Valid preference keys -- all already in the product: performance metrics
# (same columns as gk_performances) plus age, market value and minutes
# (already exposed by the API; no new metric).
PREFERENCE_METRICS = {
    "save_pct": "Save %",
    "sweeper_actions_p90": "Sweeper actions /90",
    "avg_distance_from_goal": "Average distance from goal (m)",
    "pass_success_pct": "Pass success %",
    "long_ball_pct": "Long ball %",
    "age": "Age",
    "market_value_eur": "Market value",
    "minutes": "Minutes",
}


@dataclass(frozen=True)
class Preference:
    """
    One scout preference about one metric.

    `enabled=False` means the metric is not part of the profile (ignored
    in the evaluation, not "failed"). `minimum`/`maximum` are both
    optional -- an open side means "no limit in that direction", never a
    hidden default.
    """

    metric: str
    enabled: bool = False
    weight: float = 1.0
    minimum: float | None = None
    maximum: float | None = None

    def __post_init__(self):
        if self.metric not in PREFERENCE_METRICS:
            raise ValueError(f"Unknown preference metric: '{self.metric}'")
        if self.weight < 0:
            raise ValueError(f"The weight of '{self.metric}' cannot be negative (got: {self.weight}).")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError(
                f"'{self.metric}': minimum ({self.minimum}) cannot be greater than maximum ({self.maximum})."
            )


@dataclass(frozen=True)
class ScoutingProfile:
    """
    A scouting preset -- "what I am looking for", not "how good is this
    player". `preferences` is keyed by metric.
    """

    id: str
    name: str
    description: str
    preferences: dict[str, Preference] = field(default_factory=dict)

    def enabled_preferences(self) -> list[Preference]:
        return [p for p in self.preferences.values() if p.enabled]


def _profile(profile_id: str, name: str, description: str, *prefs: Preference) -> ScoutingProfile:
    return ScoutingProfile(
        id=profile_id,
        name=name,
        description=description,
        preferences={p.metric: p for p in prefs},
    )


# Three example profiles -- scouting presets, not objective ratings. The
# minimum/maximum values are reasonable example thresholds for the domain
# (percentages, metres, years, minutes, euros), not derived from any real
# population -- the scout can adjust them.
HIGH_LINE_SWEEPER = _profile(
    "high-line-sweeper",
    "High-Line Sweeper",
    "Goalkeeper suited to a high defensive line and possession-oriented team.",
    Preference("sweeper_actions_p90", enabled=True, weight=3.0, minimum=1.0),
    Preference("avg_distance_from_goal", enabled=True, weight=2.5, minimum=13.7),
    Preference("pass_success_pct", enabled=True, weight=1.5, minimum=75.0),
    Preference("save_pct", enabled=True, weight=1.0, minimum=60.0),
    Preference("long_ball_pct", enabled=False),
    Preference("minutes", enabled=True, weight=0.5, minimum=270.0),
)

POSSESSION_GOALKEEPER = _profile(
    "possession-goalkeeper",
    "Possession Goalkeeper",
    "Comfortable building play from the back with short, reliable distribution.",
    Preference("pass_success_pct", enabled=True, weight=3.0, minimum=80.0),
    Preference("long_ball_pct", enabled=True, weight=2.0, maximum=25.0),
    Preference("save_pct", enabled=True, weight=1.0, minimum=60.0),
    Preference("sweeper_actions_p90", enabled=False),
    Preference("minutes", enabled=True, weight=0.5, minimum=270.0),
)

YOUNG_PROSPECT = _profile(
    "young-prospect",
    "Young Prospect",
    "Younger goalkeeper with a workable sample and room to develop.",
    Preference("age", enabled=True, weight=2.5, maximum=23.0),
    Preference("minutes", enabled=True, weight=1.5, minimum=180.0),
    Preference("save_pct", enabled=True, weight=1.0, minimum=55.0),
    Preference("market_value_eur", enabled=False),
)

DEFAULT_PROFILES: list[ScoutingProfile] = [HIGH_LINE_SWEEPER, POSSESSION_GOALKEEPER, YOUNG_PROSPECT]
PROFILE_REGISTRY: dict[str, ScoutingProfile] = {p.id: p for p in DEFAULT_PROFILES}


def get_profile(profile_id: str) -> ScoutingProfile | None:
    return PROFILE_REGISTRY.get(profile_id)


def parse_custom_profile(raw: str) -> ScoutingProfile:
    """
    Build a ScoutingProfile from the definition the frontend sends inline
    (same shape `_profile_dict()` in api/main.py produces) -- a profile the
    scout created or edited in the browser and that is never stored on
    the server (see customScoutingProfiles.ts in the frontend: localStorage
    is the source of truth). The backend only sees it per request, just
    as it re-evaluates the built-in ones on each request -- no new state,
    no new table.

    Reuses the validation in Preference/ScoutingProfile (unknown metric,
    negative weight, minimum > maximum) -- rules are not duplicated.

    Raises ValueError on any invalid input, or one with no usable
    criteria. The caller (the API) must turn that into an explicit error
    for the user -- never into an "empty" profile applied silently.
    """
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Custom profile is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Custom profile must be a JSON object.")

    raw_preferences = data.get("preferences")
    if not isinstance(raw_preferences, list) or not raw_preferences:
        raise ValueError("Custom profile must include a non-empty 'preferences' list.")

    preferences: list[Preference] = []
    for entry in raw_preferences:
        if not isinstance(entry, dict) or "metric" not in entry:
            raise ValueError("Each preference must be an object with a 'metric'.")
        try:
            preferences.append(
                Preference(
                    metric=entry["metric"],
                    enabled=bool(entry.get("enabled", False)),
                    weight=float(entry.get("weight", 1.0)),
                    minimum=None if entry.get("minimum") is None else float(entry["minimum"]),
                    maximum=None if entry.get("maximum") is None else float(entry["maximum"]),
                )
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid preference for '{entry.get('metric')}': {exc}") from exc

    profile = ScoutingProfile(
        id=str(data.get("id") or "custom"),
        name=str(data.get("name") or "Custom profile"),
        description=str(data.get("description") or ""),
        preferences={p.metric: p for p in preferences},
    )

    if not profile.enabled_preferences():
        raise ValueError("Custom profile has no enabled preferences -- enable at least one before matching.")

    return profile
