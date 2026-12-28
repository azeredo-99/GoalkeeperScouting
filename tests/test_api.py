"""
HTTP tests for the API, on the demo snapshot (data/demo) loaded into a
temporary SQLite database. Transfermarkt and the StatsBomb catalogue are
replaced, so nothing here touches the network.
"""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import gk_scouting.api.main as api

ROOT = Path(__file__).resolve().parents[1]
CACHES = (api._discover_rows, api._state, api._competition_names, api._season_reference_dates, api._load_aliases)


def _market():
    return pd.DataFrame(
        {
            "player_id": [1],
            "name": ["Jan Oblak"],
            "date_of_birth": ["1993-01-07"],
            "position": ["Goalkeeper"],
            "current_club_name": ["Atlético de Madrid"],
            "market_value_in_eur": [15_000_000.0],
            "highest_market_value_in_eur": [100_000_000.0],
        }
    )


def _no_network():
    raise OSError("no network")


@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("build_demo_db", ROOT / "scripts" / "build_demo_db.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = tmp_path_factory.mktemp("db") / "demo.sqlite"
    module.build(db_path=path)
    return path


@pytest.fixture
def client(demo_db, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{demo_db.as_posix()}")
    monkeypatch.setattr(api, "get_goalkeepers", _market)
    monkeypatch.setattr(api.sb, "competitions", _no_network)
    for cached in CACHES:
        cached.cache_clear()
    yield TestClient(api.app)
    for cached in CACHES:
        cached.cache_clear()


# --- data loaded once ------------------------------------------------------

def test_data_is_loaded_once_across_requests(client, monkeypatch):
    calls = []
    load = api.load_gk_performances
    monkeypatch.setattr(api, "load_gk_performances", lambda: calls.append(1) or load())

    for path in ("/api/competitions", "/api/players/search?q=oblak", "/api/players/discover", "/api/data-coverage"):
        assert client.get(path).status_code == 200

    assert len(calls) == 1


def test_requests_do_not_change_the_shared_data(client):
    before = api._state()[0].copy()
    client.get("/api/players/discover?scouting_profile_id=young-prospect")
    client.get("/api/similarity?target=Jan Oblak")
    pd.testing.assert_frame_equal(api._state()[0], before)


def test_discover_rows_match_the_profile_rows(client):
    """Discover answers from prebuilt rows: same content as the other endpoints."""
    discover = client.get("/api/players/discover").json()["results"]
    assert len(discover) == len(api._state()[0])
    rows = client.get("/api/players/Jan Oblak/performances").json()["performances"]
    key = lambda r: (r["competitionId"], r["seasonId"])  # noqa: E731
    assert sorted((r for r in discover if r["playerName"] == "Jan Oblak"), key=key) == sorted(rows, key=key)


def test_scouting_match_does_not_leak_into_the_next_discover(client):
    matched = client.get("/api/players/discover?scouting_profile_id=young-prospect&competition_id=11").json()["results"]
    assert matched and all("scoutingMatch" in r for r in matched)
    # Each row gets its own match, not its neighbour's.
    for r in matched[:5]:
        alone = client.get(
            f"/api/players/{r['playerName']}/scouting-match"
            f"?competition_id={r['competitionId']}&season_id={r['seasonId']}&profile_id=young-prospect"
        ).json()
        assert r["scoutingMatch"] == alone

    plain = client.get("/api/players/discover?competition_id=11").json()["results"]
    assert not any("scoutingMatch" in r for r in plain)


def test_discover_filters_combine(client):
    rows = client.get("/api/players/discover?competition_id=11&season_id=27&min_minutes=900&min_save_pct=70").json()["results"]
    assert rows
    assert all(
        r["competitionId"] == 11 and r["seasonId"] == 27 and r["minutes"] >= 900
        and r["metrics"]["shotStopping"]["savePct"] >= 70
        for r in rows
    )


# --- no dependency on the StatsBomb catalogue ------------------------------

def test_every_demo_competition_has_a_name_without_network(client):
    contexts = client.get("/api/data-coverage").json()["contexts"]
    assert len(contexts) == 18
    assert not [c for c in contexts if c["competitionName"].startswith("Unnamed") or c["seasonName"].startswith("Unnamed")]


def test_age_is_the_age_in_the_season(client):
    rows = client.get("/api/players/Jan Oblak/performances").json()["performances"]
    ages = {(r["competitionName"], r["seasonName"]): r["age"] for r in rows}
    assert ages[("La Liga", "2015/2016")] == 23
    assert ages[("UEFA Euro", "2024")] == 31


def test_unknown_competition_and_no_network_still_answers(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "_COMPETITIONS_FILE", tmp_path / "missing.csv")

    assert client.get("/api/players/discover").status_code == 200
    rows = client.get("/api/players/Jan Oblak/performances").json()["performances"]
    unnamed = [r for r in rows if r["source"] == "statsbomb"]
    assert unnamed
    assert all(r["competitionName"] == "Unnamed competition" and r["age"] is None for r in unnamed)


def test_catalogue_is_used_for_a_context_missing_from_the_snapshot(client, monkeypatch, tmp_path):
    full = pd.read_csv(api._COMPETITIONS_FILE, dtype={"season_name": str})
    partial = tmp_path / "competitions.csv"
    full[full["competition_id"] != 55].to_csv(partial, index=False)
    monkeypatch.setattr(api, "_COMPETITIONS_FILE", partial)
    monkeypatch.setattr(api.sb, "competitions", lambda: full)

    names = {c["name"] for c in client.get("/api/competitions").json()["competitions"]}
    assert "UEFA Euro" in names
    assert "Unnamed competition" not in names


# --- main endpoints --------------------------------------------------------

def test_unknown_player_is_404(client):
    assert client.get("/api/players/Nobody/performances").status_code == 404


def test_benchmark_and_similarity_answer(client):
    benchmark = client.get("/api/players/Jan Oblak/benchmark?competition_id=11&season_id=27").json()
    assert benchmark["available"] is True
    similar = client.get("/api/similarity?target=Jan Oblak&top_n=3").json()
    assert len(similar["results"]) == 3


# --- static frontend -------------------------------------------------------

@pytest.fixture
def site(demo_db, tmp_path, monkeypatch):
    """The app as in production: reloaded with a fake build folder."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("INDEX", encoding="utf-8")
    (dist / "favicon.svg").write_text("ICON", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    (tmp_path / "dist-other").mkdir()
    (tmp_path / "dist-other" / "secret.txt").write_text("SECRET", encoding="utf-8")

    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    # A separate module copy, so the app used by the other tests is untouched.
    spec = importlib.util.spec_from_file_location("gk_api_site", api.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return TestClient(module.app), tmp_path


def test_site_serves_build_files_and_app_routes(site):
    client, _ = site
    assert client.get("/favicon.svg").text == "ICON"
    assert client.get("/").text == "INDEX"
    assert client.get("/player/Jan%20Oblak").text == "INDEX"
    assert client.get("/api/unknown").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/..%2fsecret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/..%2fdist-other%2fsecret.txt", "/assets/..%2f..%2fsecret.txt"],
)
def test_site_never_serves_files_outside_the_build(site, path):
    client, _ = site
    assert "SECRET" not in client.get(path).text


def test_site_never_serves_an_absolute_path(site):
    client, folder = site
    absolute = (folder / "secret.txt").as_posix().lstrip("/")
    assert "SECRET" not in client.get(f"/%2f{absolute}").text
    assert "SECRET" not in client.get(f"/{absolute}").text


# --- units and labels ------------------------------------------------------

def test_distances_are_served_in_metres(client):
    raw = api.load_gk_performances()
    row = raw[(raw["player_name"] == "Jan Oblak") & raw["avg_distance_from_goal"].notna()].iloc[0]
    served = client.get("/api/players/Jan Oblak/performances").json()["performances"]
    match = next(
        p for p in served
        if p["competitionId"] == row["competition_id"] and p["seasonId"] == row["season_id"]
    )
    assert match["metrics"]["sweeping"]["avgDistanceFromGoal"] == pytest.approx(row["avg_distance_from_goal"] * 0.9144)
    assert match["metrics"]["distribution"]["avgPassLength"] == pytest.approx(row["avg_pass_length"] * 0.9144)


def test_competition_names_are_never_repeated(client):
    names = [c["name"] for c in client.get("/api/competitions").json()["competitions"]]
    assert len(names) == len(set(names))
    assert "Premier League" in names and "Premier League (FBref)" in names
