"""
gk_scouting.player_identity
---------------------------

The same goalkeeper can appear under two names: FBref uses the common name
("Alisson", "David de Gea"), StatsBomb the full legal name ("Alisson Ramsés
Becker", "David de Gea Quintana"). Without this module the app shows them
as two different players.

`build_aliases()` pairs an FBref name with a StatsBomb name only when all
of these hold:

  1. names: every token of one name is in the other (accents and special
     letters normalised, see player_matching.normalize_name);
  2. uniqueness: the FBref name fits exactly one StatsBomb name, and that
     StatsBomb name fits exactly one FBref name;
  3. no contradiction: if both names are linked to Transfermarkt, it is the
     same Transfermarkt player; and if a birth date is known (Transfermarkt)
     it matches the birth year FBref publishes.

Each pair records which checks backed it (`evidence`), so the list in
data/demo/player_aliases.csv can be reviewed by hand. Identical names in
both sources need no alias: they already group together.

The display name is the FBref one: it is the name scouts use.
"""

import pandas as pd

from .player_matching import name_tokens

ALIAS_COLUMNS = ["canonical_name", "source_name", "source", "evidence"]


def _compatible(a: tuple, b: tuple) -> bool:
    sa, sb = set(a), set(b)
    return bool(sa) and bool(sb) and (sa <= sb or sb <= sa)


def build_aliases(
    fbref_names,
    statsbomb_names,
    market_matches: pd.DataFrame,
    fbref_birth_years: dict,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Returns (aliases, rejected).

    `market_matches`: output of player_matching.match_players() for all
    names (columns statsbomb_name, player_id, date_of_birth, match_status).
    `fbref_birth_years`: FBref name -> birth year.
    """

    fbref_names = sorted(set(fbref_names))
    statsbomb_names = sorted(set(statsbomb_names))
    statsbomb_set = set(statsbomb_names)

    market = market_matches.set_index("statsbomb_name")

    def tm(name):
        if name not in market.index or market.at[name, "match_status"] != "matched":
            return None, None
        dob = pd.to_datetime(market.at[name, "date_of_birth"], errors="coerce")
        return market.at[name, "player_id"], (None if pd.isna(dob) else dob.year)

    fb_tokens = {n: name_tokens(n) for n in fbref_names}
    sb_tokens = {n: name_tokens(n) for n in statsbomb_names}

    candidates = {
        f: [s for s in statsbomb_names if _compatible(fb_tokens[f], sb_tokens[s])]
        for f in fbref_names
        if f not in statsbomb_set
    }
    reverse: dict[str, list] = {}
    for f, ss in candidates.items():
        for s in ss:
            reverse.setdefault(s, []).append(f)

    aliases, rejected = [], []

    for f, ss in candidates.items():
        if not ss:
            continue
        if len(ss) > 1:
            rejected.append((f, " | ".join(ss), "fits more than one StatsBomb name"))
            continue
        s = ss[0]
        others = [o for o in reverse[s] if o != f]
        if others or s in set(fbref_names):
            rejected.append((f, s, "StatsBomb name fits more than one FBref name"))
            continue

        evidence = ["name tokens"]
        f_id, f_year = tm(f)
        s_id, s_year = tm(s)
        born = fbref_birth_years.get(f)

        if f_id is not None and s_id is not None:
            if f_id != s_id:
                rejected.append((f, s, f"different Transfermarkt players ({f_id} vs {s_id})"))
                continue
            evidence.append("same Transfermarkt player")

        known_years = {y for y in (f_year, s_year) if y is not None}
        if born is not None and known_years:
            if any(abs(int(born) - y) > 0 for y in known_years):
                rejected.append((f, s, f"birth year {born} (FBref) vs {sorted(known_years)} (Transfermarkt)"))
                continue
            evidence.append("birth year")

        aliases.append(
            {
                "canonical_name": f,
                "source_name": s,
                "source": "statsbomb",
                "evidence": " + ".join(evidence),
            }
        )

    return (
        pd.DataFrame(aliases, columns=ALIAS_COLUMNS),
        pd.DataFrame(rejected, columns=["fbref_name", "statsbomb_name", "reason"]),
    )


def apply_aliases(performances: pd.DataFrame, aliases: pd.DataFrame) -> pd.DataFrame:
    """
    Rename aliased rows to their canonical name, keeping the name the
    source used in `source_name`. Rows without an alias are unchanged.
    """

    out = performances.copy()
    out["source_name"] = out["player_name"]

    if aliases is None or aliases.empty:
        return out

    mapping = dict(zip(aliases["source_name"], aliases["canonical_name"]))
    is_statsbomb = out["source"].eq("statsbomb") if "source" in out.columns else True
    renamed = out["player_name"].map(mapping)
    out.loc[is_statsbomb & renamed.notna(), "player_name"] = renamed[is_statsbomb & renamed.notna()]
    return out
