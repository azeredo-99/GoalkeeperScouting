"""Tests for player_matching fixes and player_identity aliases."""

import pandas as pd

from gk_scouting.player_identity import apply_aliases, build_aliases
from gk_scouting.player_matching import create_name_index, match_players, normalize_name

TM = create_name_index(
    pd.DataFrame(
        {
            "player_id": [1, 2, 3, 4],
            "name": ["Sergio Rochet", "Sergio Álvarez", "Lukasz Fabianski", "David de Gea"],
            "date_of_birth": ["1993-03-23", "1986-08-03", "1985-04-18", "1990-11-07"],
            "position": ["Goalkeeper"] * 4,
            "current_club_name": ["Internacional", "Celta", "West Ham", "Fiorentina"],
            "market_value_in_eur": [1.0, 2.0, 3.0, 4.0],
            "highest_market_value_in_eur": [1.0, 2.0, 3.0, 4.0],
        }
    )
)


def _status(name):
    row = match_players([name], TM).iloc[0]
    return row["match_status"], row["player_id"]


def test_special_letters_are_transliterated_not_deleted():
    assert normalize_name("Łukasz Fabiański") == "lukasz fabianski"
    assert normalize_name("Frederik Rønnow") == "frederik ronnow"
    assert normalize_name("Altay Bayındır") == "altay bayindir"
    assert _status("Łukasz Fabiański") == ("matched", 3)


def test_name_holding_two_transfermarkt_players_is_ambiguous_not_guessed():
    # First + last ("Sergio Álvarez") used to win: the wrong keeper.
    status, player_id = _status("Sergio Rochet Álvarez")
    assert status == "ambiguous"
    assert pd.isna(player_id)


def test_full_name_containing_one_player_still_matches():
    assert _status("David de Gea Quintana") == ("matched", 4)


def _market(names):
    return match_players(names, TM)


def test_alias_needs_unique_compatible_names_and_agreeing_birth_year():
    aliases, rejected = build_aliases(
        ["David de Gea", "Alisson"],
        ["David de Gea Quintana", "Alisson Ramsés Becker"],
        _market(["David de Gea", "David de Gea Quintana", "Alisson", "Alisson Ramsés Becker"]),
        {"David de Gea": 1990, "Alisson": 1992},
    )
    pairs = dict(zip(aliases["source_name"], aliases["canonical_name"]))
    assert pairs == {"David de Gea Quintana": "David de Gea", "Alisson Ramsés Becker": "Alisson"}
    assert "birth year" in aliases.set_index("source_name").at["David de Gea Quintana", "evidence"]
    assert rejected.empty


def test_birth_year_contradiction_is_refused():
    aliases, rejected = build_aliases(
        ["David de Gea"],
        ["David de Gea Quintana"],
        _market(["David de Gea", "David de Gea Quintana"]),
        {"David de Gea": 2001},
    )
    assert aliases.empty
    assert "birth year" in rejected.iloc[0]["reason"]


def test_name_fitting_two_statsbomb_players_is_refused():
    aliases, rejected = build_aliases(
        ["Neto"],
        ["Norberto Murara Neto", "Neto Borges"],
        _market(["Neto"]),
        {},
    )
    assert aliases.empty
    assert "more than one" in rejected.iloc[0]["reason"]


def test_apply_aliases_renames_statsbomb_rows_and_keeps_source_name():
    performances = pd.DataFrame(
        {
            "player_name": ["David de Gea Quintana", "David de Gea"],
            "source": ["statsbomb", "fbref"],
        }
    )
    aliases = pd.DataFrame(
        {
            "canonical_name": ["David de Gea"],
            "source_name": ["David de Gea Quintana"],
            "source": ["statsbomb"],
            "evidence": ["name tokens"],
        }
    )
    out = apply_aliases(performances, aliases)
    assert out["player_name"].tolist() == ["David de Gea", "David de Gea"]
    assert out["source_name"].tolist() == ["David de Gea Quintana", "David de Gea"]
