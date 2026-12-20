"""Tests for area_dominance_metrics and sweeper_detail_metrics."""

import numpy as np
import pandas as pd
import pytest

from gk_scouting.metrics import (
    area_dominance_metrics,
    high_balls_into_box,
    sweeper_detail_metrics,
)

LINEUP_A = {"lineup": [{"player": {"name": "Keeper A"}, "position": {"name": "Goalkeeper"}}]}
LINEUP_B = {"lineup": [{"player": {"name": "Keeper B"}, "position": {"name": "Goalkeeper"}}]}


def _event(**kw):
    base = {
        "id": None, "match_id": 1, "type": None, "period": 1, "minute": 0,
        "team": None, "player": None, "position": None, "tactics": None,
        "pass_cross": None, "pass_height": None, "pass_end_location": None,
        "goalkeeper_type": None, "goalkeeper_outcome": None,
        "substitution_replacement": None,
    }
    base.update(kw)
    return base


def _match():
    rows = [
        _event(type="Starting XI", team="A", tactics=LINEUP_A),
        _event(type="Starting XI", team="B", tactics=LINEUP_B),
        # Team B crosses into A's box twice, one high ball outside the box.
        _event(id="p1", type="Pass", team="B", player="Winger", minute=10, pass_cross=True, pass_end_location=[110, 40]),
        _event(id="p2", type="Pass", team="B", player="Winger", minute=20, pass_height="High Pass", pass_end_location=[115, 30]),
        _event(id="p3", type="Pass", team="B", player="Winger", minute=25, pass_height="High Pass", pass_end_location=[90, 40]),
        # Low pass into the box: not a high ball.
        _event(id="p4", type="Pass", team="B", player="Winger", minute=30, pass_height="Ground Pass", pass_end_location=[110, 40]),
        # Team A crosses into B's box once.
        _event(id="p5", type="Pass", team="A", player="Full-back", minute=50, period=2, pass_cross=True, pass_end_location=[108, 50]),
        _event(id="g1", type="Goal Keeper", team="A", player="Keeper A", position="Goalkeeper", minute=10, goalkeeper_type="Collected"),
        _event(id="g2", type="Goal Keeper", team="B", player="Keeper B", position="Goalkeeper", minute=50, period=2, goalkeeper_type="Punch"),
        # A dropped catch does not count as a stop.
        _event(id="g3", type="Goal Keeper", team="A", player="Keeper A", position="Goalkeeper", minute=20, goalkeeper_type="Collected", goalkeeper_outcome="Fail"),
        _event(id="end", type="Pass", team="A", player="Full-back", minute=90, period=2, pass_height="Ground Pass", pass_end_location=[50, 40]),
    ]
    return pd.DataFrame(rows)


def _gk_events(events):
    gk = events[events["type"] == "Goal Keeper"].copy()
    gk["x"] = np.nan
    gk["y"] = np.nan
    return gk


def test_only_high_balls_ending_in_the_box_count():
    balls = high_balls_into_box(_match())
    assert sorted(balls["id"]) == ["p1", "p2", "p5"]


def test_each_ball_is_faced_by_the_other_teams_keeper():
    events = _match()
    result = area_dominance_metrics(events, _gk_events(events))
    assert result.loc["Keeper A", "high_balls_faced"] == 2
    assert result.loc["Keeper B", "high_balls_faced"] == 1
    assert result.loc["Keeper A", "high_balls_claimed"] == 1
    assert result.loc["Keeper B", "high_balls_punched"] == 1
    assert result.loc["Keeper A", "high_ball_stop_pct"] == pytest.approx(50.0)
    assert result.loc["Keeper B", "high_ball_stop_pct"] == pytest.approx(100.0)


def test_sweeper_detail_outside_box_and_claim_share():
    gk = pd.DataFrame(
        {
            "player": ["K", "K", "K", "K"],
            "goalkeeper_type": ["Keeper Sweeper"] * 3 + ["Shot Saved"],
            "goalkeeper_outcome": ["Claim", "Clear", "Clear", None],
            "x": [10.0, 25.0, 15.0, 5.0],
            "y": [40.0, 40.0, 70.0, 40.0],
        }
    )
    result = sweeper_detail_metrics(gk)
    # (25, 40) is beyond the 18-yard line; (15, 70) is wide of the box.
    assert result.loc["K", "sweeper_actions_outside_box"] == 2
    assert result.loc["K", "sweeper_claim_pct"] == pytest.approx(100 / 3)


def test_keeper_without_sweeper_actions_has_no_row():
    gk = pd.DataFrame(
        {"player": ["K"], "goalkeeper_type": ["Shot Saved"], "goalkeeper_outcome": [None], "x": [5.0], "y": [40.0]}
    )
    assert sweeper_detail_metrics(gk).empty
