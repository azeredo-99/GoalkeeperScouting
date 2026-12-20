"""
Goalkeeper Scouting -- similarity engine.

- fully vectorised;
- weights per dimension;
- 100% only when every metric used is identical;
- minutes only as an eligibility filter;
- candidate explanations without recomputing the whole pool.
"""

import numpy as np
import pandas as pd


STYLE_FEATURES = [
    "sweeper_actions_p90",
    "avg_distance_from_goal",
    "save_pct",
    "pass_success_pct",
    "avg_pass_length",
    "long_ball_pct",
]


DIMENSION_FEATURES = {
    "Shot Stopping": [
        "save_pct",
    ],
    "Distribution": [
        "pass_success_pct",
        "avg_pass_length",
        "long_ball_pct",
    ],
    "Proactivity": [
        "sweeper_actions_p90",
        "avg_distance_from_goal",
    ],
}


# One full match. Unit used to round minute thresholds, so defaults land on
# numbers a scout reads as "N matches".
MATCH_MINUTES = 90

# Absolute minimum threshold when the sample is too small for a percentile.
MIN_MINUTES_FLOOR = 90


def default_min_minutes(minutes) -> int:
    """
    Pick a minutes threshold from the sample's real distribution.

    Rule: the 25th percentile, rounded down to a multiple of 90.

    Why the 25th percentile: about three quarters of the sample stays
    eligible, so the feature shows candidates on first use without letting
    in goalkeepers with tiny samples. Why round to 90: a threshold of "270
    minutes" reads as three matches; "286 minutes" reads as nothing.

    A fixed value does not work because samples differ a lot between
    datasets: in the 2022 World Cup the 25th percentile is 286 minutes, in
    the multi-competition dataset 190. A default of 720 (the old value) left
    2 of the World Cup's 41 goalkeepers eligible.
    """

    values = pd.to_numeric(
        pd.Series(minutes),
        errors="coerce",
    ).dropna()

    if values.empty:
        return MIN_MINUTES_FLOOR

    p25 = float(
        values.quantile(0.25)
    )

    floored = int(
        p25 // MATCH_MINUTES * MATCH_MINUTES
    )

    return max(
        MIN_MINUTES_FLOOR,
        floored,
    )


FEATURE_LABELS = {
    "sweeper_actions_p90": "proactivity off the line",
    "avg_distance_from_goal": "average distance from goal",
    "save_pct": "save percentage",
    "pass_success_pct": "pass success",
    "avg_pass_length": "average pass length",
    "long_ball_pct": "long-ball tendency",
}


def _available_features(table, features):
    result = []

    for feature in features:
        if feature not in table.columns:
            continue

        values = pd.to_numeric(
            table[feature],
            errors="coerce",
        )

        if values.notna().sum() >= 2:
            result.append(feature)

    return result


def _robust_zscore(table, features):
    """
    Robust z-score per column.

    Returns a table with the same rows and only the requested features.
    """
    values = (
        table[features]
        .apply(pd.to_numeric, errors="coerce")
        .astype(float)
    )

    median = values.median()
    q1 = values.quantile(0.25)
    q3 = values.quantile(0.75)
    iqr = q3 - q1

    # Fallback for columns with IQR=0.
    std = values.std(ddof=0)

    scale = iqr * 0.7413
    scale = scale.where(
        scale.abs() > 1e-12,
        std,
    )
    scale = scale.where(
        scale.abs() > 1e-12,
        1.0,
    )

    return (
        values
        .sub(median, axis="columns")
        .div(scale, axis="columns")
    )


DEFAULT_DIMENSION_WEIGHTS = {
    "Shot Stopping": 30.0,
    "Distribution": 35.0,
    "Proactivity": 35.0,
}


def normalise_dimension_weights(dimension_weights=None):
    """
    Turn raw weights into the share actually used in the calculation.

    Weights are always divided by their sum, so 30/35/35 and 10/10/10 are
    NOT equivalent -- but 30/35/35 and 60/70/70 are. What counts is the
    ratio between dimensions, never the absolute value or how far it is
    from 100. Public so the interface can show the user the real share
    instead of what they typed.

    Returns a dict whose values sum to 1.0.

    Raises:
        ValueError if a weight is negative, or if the sum is zero (then
        there is no dimension to compare).
    """

    source = (
        DEFAULT_DIMENSION_WEIGHTS
        if dimension_weights is None
        else dimension_weights
    )

    values = {}

    for dimension in DIMENSION_FEATURES:
        try:
            value = float(
                source.get(dimension, 0)
            )
        except (TypeError, ValueError):
            value = 0.0

        if value < 0:
            raise ValueError(
                f"The weight of '{dimension}' cannot be negative "
                f"(got: {value})."
            )

        values[dimension] = value

    total = sum(values.values())

    if total <= 0:
        raise ValueError(
            "The sum of the weights must be greater than 0."
        )

    return {
        key: value / total
        for key, value in values.items()
    }


def _effective_feature_weights(
    available_features,
    dimension_weights=None,
):
    dimensions = normalise_dimension_weights(
        dimension_weights
    )

    feature_weights = {}

    for dimension, dimension_weight in dimensions.items():
        features = [
            feature
            for feature in DIMENSION_FEATURES[dimension]
            if feature in available_features
        ]

        if not features:
            continue

        share = dimension_weight / len(features)

        for feature in features:
            feature_weights[feature] = share

    total = sum(feature_weights.values())

    if total <= 0:
        raise ValueError(
            "Not enough metrics to compute similarity."
        )

    return {
        feature: weight / total
        for feature, weight in feature_weights.items()
    }


def _similarity_matrix(
    z,
    target_player,
    feature_weights,
):
    """
    Compute every similarity in NumPy at once.

    score = weighted mean(exp(-1.15 * abs(delta)))
    """
    features = list(feature_weights.keys())

    matrix = z[features].to_numpy(dtype=float)
    target = z.loc[
        target_player,
        features,
    ].to_numpy(dtype=float)

    weights = np.array(
        [
            feature_weights[feature]
            for feature in features
        ],
        dtype=float,
    )

    delta = np.abs(
        matrix - target
    )

    feature_similarity = np.exp(
        -1.15 * delta
    )

    scores = (
        feature_similarity
        @ weights
    )

    return scores


def find_similar_goalkeepers(
    table: pd.DataFrame,
    target_player: str,
    top_n: int = 5,
    features=None,
    min_minutes: int = 180,
    dimension_weights=None,
) -> pd.DataFrame:
    """
    Find the goalkeepers most similar to the target.

    Runs only when called, and every comparison is vectorised.
    """

    if table is None or table.empty:
        return pd.DataFrame()

    if target_player not in table.index:
        raise ValueError(
            f"'{target_player}' is not in the performance table."
        )

    if "minutes" not in table.columns:
        raise ValueError(
            "The table has no 'minutes' column."
        )

    requested = list(
        features or STYLE_FEATURES
    )

    requested = [
        feature
        for feature in requested
        if feature in STYLE_FEATURES
    ]

    available = _available_features(
        table,
        requested,
    )

    if not available:
        raise ValueError(
            "Not enough metrics."
        )

    minutes = pd.to_numeric(
        table["minutes"],
        errors="coerce",
    )

    pool = table.loc[
        minutes >= min_minutes
    ].copy()

    pool = pool.dropna(
        subset=available
    )

    if target_player not in pool.index:
        raise ValueError(
            f"'{target_player}' does not have at least "
            f"{min_minutes} minutes with complete data."
        )

    if len(pool) <= 1:
        return pd.DataFrame()

    z = _robust_zscore(
        pool,
        available,
    )

    weights = _effective_feature_weights(
        available,
        dimension_weights,
    )

    scores = _similarity_matrix(
        z,
        target_player,
        weights,
    )

    scores = pd.Series(
        scores,
        index=z.index,
        name="similarity_pct",
    )

    scores = scores.drop(
        labels=[target_player],
        errors="ignore",
    )

    result = (
        scores
        .sort_values(
            ascending=False,
        )
        .head(
            int(top_n)
        )
        .to_frame()
    )

    result["similarity_pct"] = (
        result["similarity_pct"] * 100
    )

    result["similarity"] = (
        result["similarity_pct"] / 100
    )

    context = [
        feature
        for feature in STYLE_FEATURES
        if feature in pool.columns
    ]

    result = result.join(
        pool[
            context + ["minutes"]
        ]
    )

    order = [
        "similarity_pct",
        "similarity",
        "minutes",
        *context,
    ]

    return result[
        list(
            dict.fromkeys(
                [
                    column
                    for column in order
                    if column in result.columns
                ]
            )
        )
    ]


def explain_similarity(
    table: pd.DataFrame,
    target_player: str,
    candidate: str,
    features=None,
) -> str:
    """Short explanation of the closest and the largest difference."""

    features = [
        feature
        for feature in (
            features or STYLE_FEATURES
        )
        if feature in table.columns
    ]

    if (
        target_player not in table.index
        or candidate not in table.index
    ):
        return "Not enough data to explain this candidate."

    pair = table.loc[
        [target_player, candidate],
        features,
    ].apply(
        pd.to_numeric,
        errors="coerce",
    )

    valid = [
        feature
        for feature in features
        if pair[feature].notna().all()
    ]

    if not valid:
        return "Not enough data to explain this candidate."

    z = _robust_zscore(
        table,
        valid,
    )

    differences = (
        z.loc[
            candidate,
            valid,
        ]
        - z.loc[
            target_player,
            valid,
        ]
    ).abs()

    closest = differences.idxmin()
    furthest = differences.idxmax()

    if differences[furthest] < 0.25:
        return (
            f"{candidate} has a very close profile to "
            f"{target_player}, with only small differences across the analysed metrics."
        )

    target_value = z.loc[
        target_player,
        furthest,
    ]
    candidate_value = z.loc[
        candidate,
        furthest,
    ]

    direction = (
        "above"
        if candidate_value > target_value
        else "below"
    )

    return (
        f"{candidate} is most similar to {target_player} in "
        f"{FEATURE_LABELS.get(closest, closest)}, "
        f"but sits {direction} the reference profile in "
        f"{FEATURE_LABELS.get(furthest, furthest)}."
    )