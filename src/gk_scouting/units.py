"""
Distances in metres.

StatsBomb pitch coordinates are in yards (120 x 80), so the ingestion
pipeline stores every distance in yards, exactly as the events give it.
The apps convert once, right after loading, so everything a user sees or
sets -- metric values, benchmarks, similarity, scouting-profile thresholds
-- is in metres. Similarity uses robust z-scores and the benchmark uses
percentiles, so neither result changes with the unit.
"""

import pandas as pd

YARD_IN_METRES = 0.9144

DISTANCE_COLUMNS = ("avg_distance_from_goal", "max_distance_from_goal", "avg_pass_length")


def yards_to_metres(value: float) -> float:
    return value * YARD_IN_METRES


def distances_in_metres(performances: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with the distance columns converted from yards to metres (NULL stays NULL)."""
    converted = performances.copy()
    for column in DISTANCE_COLUMNS:
        if column in converted.columns:
            converted[column] = pd.to_numeric(converted[column], errors="coerce") * YARD_IN_METRES
    return converted
