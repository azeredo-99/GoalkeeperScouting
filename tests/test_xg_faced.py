"""Tests for metrics.xg_faced_metrics (goals prevented vs calibrated xG)."""

import numpy as np
import pandas as pd
import pytest

from gk_scouting.metrics import xg_faced_metrics


def _keeper_events(rows):
    return pd.DataFrame(rows, columns=["player", "goalkeeper_type", "related_events"])


SHOTS = pd.DataFrame(
    {
        "id": ["s1", "s2", "s3", "s4", "s5"],
        "shot_statsbomb_xg": [0.1, 0.3, 0.2, 0.4, 0.5],
    }
)


def test_calibrated_goals_prevented_sums_to_zero_over_the_context():
    events = _keeper_events(
        [
            ("A", "Shot Saved", ["x", "s1"]),
            ("A", "Goal Conceded", ["s2"]),
            ("B", "Shot Saved", ["s3"]),
            ("B", "Shot Saved to Post", ["s4"]),
            ("B", "Goal Conceded", ["s5"]),
        ]
    )
    result = xg_faced_metrics(events, SHOTS)

    # 2 goals from 1.5 xG -> k = 4/3
    assert result.loc["A", "expected_goals_conceded"] == pytest.approx(0.4 * 4 / 3)
    assert result.loc["B", "expected_goals_conceded"] == pytest.approx(1.1 * 4 / 3)
    assert result.loc["A", "goals_prevented"] == pytest.approx(0.4 * 4 / 3 - 1)
    assert result["goals_prevented"].sum() == pytest.approx(0.0)


def test_off_target_shots_and_penalties_are_ignored():
    events = _keeper_events(
        [
            ("A", "Shot Saved", ["s1"]),
            ("A", "Goal Conceded", ["s2"]),
            ("A", "Shot Faced", ["s3"]),
            ("A", "Penalty Conceded", ["s4"]),
        ]
    )
    result = xg_faced_metrics(events, SHOTS)
    # Only s1 + s2 count: 1 goal from 0.4 xG -> k = 2.5 -> expected 1.0
    assert result.loc["A", "expected_goals_conceded"] == pytest.approx(1.0)
    assert result.loc["A", "goals_prevented"] == pytest.approx(0.0)


def test_no_on_target_shots_gives_no_row_not_zero():
    events = _keeper_events([("A", "Shot Faced", ["s1"])])
    result = xg_faced_metrics(events, SHOTS)
    assert "A" not in result.index


def test_missing_link_to_xg_is_nan_not_zero():
    events = _keeper_events(
        [
            ("A", "Shot Saved", ["s1"]),
            ("A", "Goal Conceded", ["s2"]),
            ("B", "Shot Saved", ["unknown"]),
        ]
    )
    result = xg_faced_metrics(events, SHOTS)
    assert np.isnan(result.loc["B", "expected_goals_conceded"])
    assert np.isnan(result.loc["B", "goals_prevented"])


def test_without_shots_returns_empty():
    events = _keeper_events([("A", "Shot Saved", ["s1"])])
    assert xg_faced_metrics(events, None).empty
