"""
gk_scouting
-----------

Goalkeeper scouting library built on StatsBomb Open Data, FBref season
statistics and Transfermarkt market context.

Modules by responsibility:

    data_loader       StatsBomb event ingestion
    open_data_slim    cached slim extraction of the raw open-data JSON
    metrics           events -> per-goalkeeper metrics
    benchmarking      percentiles against peers in the same context
    similarity_engine profile comparison and similar-player search
    market_data       Transfermarkt market data
    player_matching   StatsBomb/FBref names -> Transfermarkt players
    player_identity   one goalkeeper, one name across sources
    fbref_mapping     FBref 2024/25 import
    visuals           comparison radar and sweeper map
    readable_report   plain-text reports
    api               FastAPI app behind the React frontend

The entry points (`main.py`, `streamlit_app.py`, `ingest_*.py`,
`download_extended_data.py`, `scripts/`) live outside this package and
use it.
"""

__all__ = [
    "data_loader",
    "market_data",
    "metrics",
    "player_matching",
    "readable_report",
    "similarity_engine",
    "visuals",
]
