"""
Data Coverage -- an internal view of how much the system "knows" per
competition/season, built only from the data already in
`gk_performances`. Not an end-user page and it invents no number: each
count comes straight from the loaded DataFrame (the same source
`discovery.py`/`benchmarking.py` use).

The status thresholds reuse the cut-offs in `benchmarking` (MIN_PEERS and
NORMAL_PEERS comparable peers) -- not a new scale made up for this page.
"""

import pandas as pd

from .benchmarking import MIN_PEERS, NORMAL_PEERS, min_minutes_for


def _status(benchmarkable: int) -> str:
    if benchmarkable == 0:
        return "insufficient"
    if benchmarkable < MIN_PEERS:
        return "limited"
    if benchmarkable < NORMAL_PEERS:
        return "partial"
    return "strong"


def build_coverage(performances: pd.DataFrame, min_minutes: float | None = None) -> list[dict]:
    """
    One row per (competition_id, season_id) actually present in the data:
    total goalkeepers with a performance in that context, and how many
    reach the context's minimum minutes (the same threshold the Benchmark
    uses) -- that is, how many would form a usable peer pool.
    """
    if performances.empty:
        return []

    rows = []
    grouped = performances.groupby(["competition_id", "season_id"])
    for (competition_id, season_id), group in grouped:
        # Same per-context threshold as the Benchmark (see
        # benchmarking.context_min_minutes) unless one is forced.
        threshold = min_minutes if min_minutes is not None else min_minutes_for(group["minutes"])
        benchmarkable = int((group["minutes"] >= threshold).sum())
        # A context (competition_id, season_id) always comes entirely from
        # one source -- the synthetic FBref IDs never clash with StatsBomb
        # IDs (see fbref_mapping.py). `source` reflects that: if a context
        # ever had both sources, this would show the first one found,
        # which would mean the no-mixing guarantee had failed.
        rows.append(
            {
                "competition_id": int(competition_id),
                "season_id": int(season_id),
                "source": group["source"].iloc[0],
                "total_goalkeepers": int(len(group)),
                "benchmarkable_goalkeepers": benchmarkable,
                "min_minutes": threshold,
                "status": _status(benchmarkable),
            }
        )

    return sorted(rows, key=lambda r: r["benchmarkable_goalkeepers"], reverse=True)
