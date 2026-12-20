import re
import unicodedata
from typing import Iterable

import pandas as pd


# =========================================================
# NORMALIZAÇÃO
# =========================================================

_TRANSLITERATION = str.maketrans(
    {
        "ł": "l",
        "ø": "o",
        "ı": "i",
        "đ": "d",
        "ð": "d",
        "þ": "th",
        "ß": "ss",
        "æ": "ae",
        "œ": "oe",
    }
)


def normalize_name(name: str) -> str:
    """Normaliza um nome para matching rápido e consistente."""

    if pd.isna(name):
        return ""

    name = str(name).lower().strip()

    # Letters that NFKD does not decompose would otherwise be deleted by
    # the filter below ("łukasz fabiański" -> "ukasz fabianski").
    name = name.translate(_TRANSLITERATION)

    name = unicodedata.normalize(
        "NFKD",
        name,
    )

    name = "".join(
        char
        for char in name
        if not unicodedata.combining(char)
    )

    # Mantemos apenas letras/números/espaços.
    name = re.sub(r"[^a-z0-9\s]", "", name)
    name = re.sub(r"\s+", " ", name)

    return name.strip()


def name_tokens(name: str) -> tuple[str, ...]:
    """Devolve os tokens de um nome normalizado."""

    normalized = normalize_name(name)

    if not normalized:
        return ()

    return tuple(normalized.split())


# =========================================================
# ÍNDICES
# =========================================================

def create_name_index(
    transfermarkt_players: pd.DataFrame,
) -> pd.DataFrame:
    """
    Prepara a base Transfermarkt para matching.

    Além das colunas de compatibilidade já usadas pelo projeto,
    cria:
        - first_name
        - last_name
    """

    df = transfermarkt_players.copy()

    if "name" not in df.columns:
        raise ValueError(
            "A base Transfermarkt tem de conter a coluna 'name'."
        )

    normalized = (
        df["name"]
        .fillna("")
        .astype(str)
        .map(normalize_name)
    )

    df["normalized_name"] = normalized
    df["name_tokens"] = normalized.map(
        lambda value: tuple(value.split()) if value else ()
    )

    df["first_name"] = normalized.map(
        lambda value: value.split()[0] if value else ""
    )

    df["last_name"] = normalized.map(
        lambda value: value.split()[-1] if value else ""
    )

    return df


def _build_indexes(
    transfermarkt_players: pd.DataFrame,
):
    """
    Cria índices O(1) para exact, first+last e tokens.

    Os índices são mantidos em dicionários Python leves.
    """

    if (
        "normalized_name" not in transfermarkt_players.columns
        or "name_tokens" not in transfermarkt_players.columns
        or "first_name" not in transfermarkt_players.columns
        or "last_name" not in transfermarkt_players.columns
    ):
        transfermarkt_players = create_name_index(
            transfermarkt_players
        )

    exact_index: dict[str, list] = {}
    first_last_index: dict[tuple[str, str], list] = {}
    token_index: dict[str, list] = {}

    for idx, row in transfermarkt_players[
        [
            "normalized_name",
            "name_tokens",
            "first_name",
            "last_name",
        ]
    ].iterrows():

        normalized = row["normalized_name"]

        if normalized:
            exact_index.setdefault(
                normalized,
                [],
            ).append(idx)

        first = row["first_name"]
        last = row["last_name"]

        if first and last:
            first_last_index.setdefault(
                (first, last),
                [],
            ).append(idx)

        for token in set(row["name_tokens"]):
            if len(token) >= 3:
                token_index.setdefault(
                    token,
                    [],
                ).append(idx)

    return (
        transfermarkt_players,
        exact_index,
        first_last_index,
        token_index,
    )


# =========================================================
# MATCH INDIVIDUAL
# =========================================================

def _match_indexed(normalized, players, exact_index, first_last_index, token_index):
    """
    Core matcher, shared by match_player() and match_players().

    Returns (row or None, status), status in matched / ambiguous /
    not_found. Order:

        1. exact normalized name, if it names one player;
        2. Transfermarkt names whose tokens are all inside this name
           (e.g. "Unai Simón" inside "Unai Simón Mendibil"). One such
           player: matched. Two or more: ambiguous;
        3. first + last token, if it names one player.

    Step 2 runs before 3 on purpose. Spanish names carry two surnames
    and the last one is the mother's: "Sergio Rochet Álvarez" holds both
    "Sergio Rochet" (the right player, born 1993) and "Sergio Álvarez"
    (a different keeper, born 1986). First + last alone picked the wrong
    one. When the name holds two Transfermarkt players, there is no safe
    choice, so it is left unmatched: a missing market value is better
    than another player's.
    """

    if not normalized:
        return None, "not_found"

    exact = list(dict.fromkeys(exact_index.get(normalized, [])))
    if len(exact) == 1:
        return players.loc[exact[0]], "matched"

    tokens = tuple(normalized.split())
    if len(tokens) < 2:
        return None, "ambiguous" if len(exact) > 1 else "not_found"

    name_tokens_set = set(tokens)
    candidates = set()
    for token in name_tokens_set:
        if len(token) >= 3:
            candidates.update(token_index.get(token, []))

    contained = [
        idx
        for idx in candidates
        if len(set(players.at[idx, "name_tokens"])) >= 2
        and set(players.at[idx, "name_tokens"]).issubset(name_tokens_set)
    ]
    contained_ids = list(dict.fromkeys(contained))

    if len(contained_ids) > 1:
        return None, "ambiguous"
    if len(contained_ids) == 1:
        return players.loc[contained_ids[0]], "matched"

    first_last = list(dict.fromkeys(first_last_index.get((tokens[0], tokens[-1]), [])))
    if len(first_last) == 1:
        return players.loc[first_last[0]], "matched"
    if len(first_last) > 1 or len(exact) > 1:
        return None, "ambiguous"

    return None, "not_found"


def match_player(
    statsbomb_name: str,
    transfermarkt_players: pd.DataFrame,
):
    """Match one name (see _match_indexed). Returns the row or None."""

    if pd.isna(statsbomb_name):
        return None

    players, exact_index, first_last_index, token_index = _build_indexes(transfermarkt_players)
    row, _ = _match_indexed(
        normalize_name(statsbomb_name), players, exact_index, first_last_index, token_index
    )
    return row


# =========================================================
# MATCH MULTIPLE
# =========================================================

_MARKET_FIELDS = (
    "date_of_birth",
    "current_club_name",
    "market_value_in_eur",
    "highest_market_value_in_eur",
)


def _match_many(
    statsbomb_players,
    transfermarkt_players: pd.DataFrame,
):
    """Batch matching, building the indexes once."""

    players, exact_index, first_last_index, token_index = _build_indexes(transfermarkt_players)

    rows = []
    for player in sorted({p for p in statsbomb_players if not pd.isna(p)}):
        match, status = _match_indexed(
            normalize_name(player), players, exact_index, first_last_index, token_index
        )
        row = {
            "statsbomb_name": player,
            "transfermarkt_name": None if match is None else match.get("name"),
            "player_id": None if match is None else match.get("player_id"),
            "match_status": status,
        }
        for field in _MARKET_FIELDS:
            row[field] = None if match is None else match.get(field)
        rows.append(row)

    columns = [
        "statsbomb_name", "transfermarkt_name", "player_id",
        *_MARKET_FIELDS, "match_status",
    ]
    return pd.DataFrame(rows, columns=columns)


def match_players(
    statsbomb_players,
    transfermarkt_players: pd.DataFrame,
) -> pd.DataFrame:
    """Faz matching em lote de vários jogadores."""

    return _match_many(
        statsbomb_players,
        transfermarkt_players,
    )


def enrich_scouting_table(
    scouting_table: pd.DataFrame,
    transfermarkt_players: pd.DataFrame,
) -> pd.DataFrame:
    """Junta métricas StatsBomb com dados Transfermarkt."""

    market = _match_many(
        scouting_table.index,
        transfermarkt_players,
    ).set_index(
        "statsbomb_name"
    )

    return scouting_table.join(
        market,
        how="left",
    )