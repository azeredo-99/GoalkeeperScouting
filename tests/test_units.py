import math

import pandas as pd

from gk_scouting.units import DISTANCE_COLUMNS, distances_in_metres, yards_to_metres


def test_one_yard_is_0_9144_metres():
    assert yards_to_metres(40) == 36.576


def test_only_distance_columns_change_and_missing_stays_missing():
    df = pd.DataFrame(
        {
            "avg_distance_from_goal": [10.0, None],
            "max_distance_from_goal": [20.0, None],
            "avg_pass_length": [50.0, None],
            "save_pct": [70.0, 80.0],
        }
    )
    out = distances_in_metres(df)
    assert out["avg_distance_from_goal"].iloc[0] == 9.144
    assert out["avg_pass_length"].iloc[0] == 45.72
    assert all(math.isnan(out[c].iloc[1]) for c in DISTANCE_COLUMNS)
    assert out["save_pct"].tolist() == [70.0, 80.0]
    assert df["avg_distance_from_goal"].iloc[0] == 10.0  # the input is not modified
