"""
gk_scouting.market_data
-----------------------

Transfermarkt market context (current club, market value, date of birth)
from the public dataset behind transfermarkt-datasets.

The players file is downloaded once to data/transfermarkt_players.csv.gz
and read from there afterwards. The Docker image downloads it at build
time, so the demo never fetches it on a cold start.
"""

import os
import re
import urllib.request

import pandas as pd


TRANSFERMARKT_URL = (
    "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/"
    "data/players.csv.gz"
)

LOCAL_DATA_DIR = "data"
LOCAL_PLAYERS_FILE = os.path.join(LOCAL_DATA_DIR, "transfermarkt_players.csv.gz")

DOWNLOAD_TIMEOUT = 30

# Identify the client honestly instead of posing as a browser.
HEADERS = {"User-Agent": "goalkeeper-scouting-portfolio/1.0"}

MARKET_COLUMNS = [
    "player_id",
    "name",
    "date_of_birth",
    "position",
    "current_club_name",
    "market_value_in_eur",
    "highest_market_value_in_eur",
]


# =========================================================
# DOWNLOAD AND LOAD
# =========================================================

def download_transfermarkt_players() -> bool:
    """Download the players file to LOCAL_PLAYERS_FILE. Returns success."""

    os.makedirs(LOCAL_DATA_DIR, exist_ok=True)
    print("Downloading Transfermarkt players...")

    try:
        request = urllib.request.Request(TRANSFERMARKT_URL, headers=HEADERS)
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:
            with open(LOCAL_PLAYERS_FILE, "wb") as file:
                while chunk := response.read(1024 * 1024):
                    file.write(chunk)
    except Exception as error:
        print(f"Transfermarkt download failed: {error}")
        return False

    print("Transfermarkt players downloaded.")
    return True


def _read_local_players() -> pd.DataFrame:
    players = pd.read_csv(LOCAL_PLAYERS_FILE, compression="gzip")
    print(f"Transfermarkt players loaded: {len(players):,}.")
    return players


def load_transfermarkt_players() -> pd.DataFrame:
    """
    Load the players table: the local copy if there is one, otherwise
    download it first. Returns an empty DataFrame if both fail.
    """

    if os.path.exists(LOCAL_PLAYERS_FILE):
        try:
            return _read_local_players()
        except Exception as error:
            print(f"Could not read the local copy ({error}); downloading again...")

    if not download_transfermarkt_players():
        return pd.DataFrame()

    try:
        return _read_local_players()
    except Exception as error:
        print(f"Could not read the downloaded file: {error}")
        return pd.DataFrame()


# =========================================================
# GOALKEEPERS
# =========================================================

def get_goalkeepers() -> pd.DataFrame:
    """
    Goalkeepers only, with MARKET_COLUMNS (missing ones added as None),
    market values as numbers, most valuable first.
    """

    players = load_transfermarkt_players()
    if players.empty:
        return pd.DataFrame()

    if "position" not in players.columns:
        print("Transfermarkt data has no 'position' column.")
        return pd.DataFrame()

    positions = players["position"].fillna("").astype(str).str.strip().str.lower()
    goalkeepers = players[positions == "goalkeeper"].copy()

    for column in MARKET_COLUMNS:
        if column not in goalkeepers.columns:
            goalkeepers[column] = None
    goalkeepers = goalkeepers[MARKET_COLUMNS]

    for column in ("market_value_in_eur", "highest_market_value_in_eur"):
        goalkeepers[column] = pd.to_numeric(goalkeepers[column], errors="coerce")

    goalkeepers = goalkeepers.sort_values(
        "market_value_in_eur", ascending=False, na_position="last"
    ).reset_index(drop=True)

    print(f"Goalkeepers found: {len(goalkeepers):,}")
    return goalkeepers


# =========================================================
# MARKET VALUE
# =========================================================

def format_market_value(value):
    """
    Format a market value.

    Examples:

        50000000 -> €50.0M
        12500000 -> €12.5M
        500000   -> €500K
        75000    -> €75K
    """

    if pd.isna(value):

        return "N/A"

    try:

        value = float(value)

    except (
        TypeError,
        ValueError,
    ):

        return "N/A"

    if value >= 1_000_000:

        return (
            f"€{value / 1_000_000:.1f}M"
        )

    if value >= 1_000:

        return (
            f"€{value / 1_000:.0f}K"
        )

    return (
        f"€{value:.0f}"
    )


# =========================================================
# AGE
# =========================================================

def season_reference_date(season_name: str) -> pd.Timestamp:
    """
    Reference date for "age in this season", taken from the season name
    (e.g. "2015/2016" -> 1 July 2016; "2018" -> 1 July 2018). European
    club seasons span two calendar years; the year the season ends is
    used, since most of it is played then. Single-year seasons
    (tournaments, MLS) use that year.

    1 July is a deliberate, documented convention, not an exact match
    date -- the data is aggregated per competition/season, not per match,
    so there is nothing finer to use.
    """
    years = re.findall(r"\d{4}", season_name or "")
    if not years:
        raise ValueError(f"Could not read a year from the season name: '{season_name}'")
    return pd.Timestamp(year=int(years[-1]), month=7, day=1)


def calculate_age(date_of_birth, as_of: pd.Timestamp | None = None):
    """
    Age on the reference date `as_of`.

    All data in this project is from past seasons, so callers should pass
    `as_of=season_reference_date(...)` with the season's name. Without
    `as_of` it falls back to `pd.Timestamp.today()` -- current age -- which
    is never the right default next to a historical performance sample.
    """

    if pd.isna(date_of_birth):

        return None

    try:

        birth_date = pd.to_datetime(
            date_of_birth
        )

        reference = as_of if as_of is not None else pd.Timestamp.today()

        age = (
            reference.year
            - birth_date.year
            - (
                (reference.month, reference.day)
                < (
                    birth_date.month,
                    birth_date.day,
                )
            )
        )

        return age

    except Exception:

        return None