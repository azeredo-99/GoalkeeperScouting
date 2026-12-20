"""
Funções puras para o Performance Benchmark do Player Profile (v1).

Responde a uma pergunta contextual: "como é que este guarda-redes se
compara aos pares dele nesta competição/época?" -- nunca uma pergunta
global ("é bom guarda-redes?"). Por isso o peer group é sempre
competition + season + minimum minutes, nunca uma população universal.

Vive fora de `streamlit_app.py`/`api/main.py` pela mesma razão que
`discovery.py`/`comparison.py`/`similarity_view.py`: é pura, testável
sem BD nem FastAPI. Não recalcula nenhuma métrica -- lê exclusivamente
colunas já produzidas por `metrics.py`.
"""

import pandas as pd

# (key, coluna em gk_performances, label legível, categoria do Player
# Profile) -- só as 5 métricas validadas na análise de viabilidade.
BENCHMARK_METRICS = [
    ("save_pct", "save_pct", "Save %", "Shot Stopping"),
    ("goals_prevented_p90", "goals_prevented_p90", "Goals prevented /90", "Shot Stopping"),
    ("sweeper_actions_p90", "sweeper_actions_p90", "Actions /90", "Sweeping"),
    ("avg_distance_from_goal", "avg_distance_from_goal", "Avg. distance", "Sweeping"),
    ("sweeper_outside_box_p90", "sweeper_outside_box_p90", "Outside box /90", "Sweeping"),
    ("high_ball_stop_pct", "high_ball_stop_pct", "High balls stopped", "Area"),
    ("pass_success_pct", "pass_success_pct", "Pass success", "Distribution"),
    ("long_ball_pct", "long_ball_pct", "Long ball %", "Distribution"),
]

# Sample rules (audit, 2026-12-20). 450 minutes (5 matches) was too small:
# save % needs dozens of shots on target before it means much, and a
# 180-minute sample could show a 100th percentile.
#
#   * League seasons: peers and the player need at least 900 minutes
#     (10 full matches).
#   * Short competitions (World Cup, Euro, AFCON...) cannot reach 900: no
#     keeper plays more than 7 matches. There the threshold is half the
#     minutes of the most-used keeper in that competition (e.g. 345 at the
#     2022 World Cup, where the maximum was 690).
#
#   * Never below 180 minutes (two full matches), so a context with a
#     single published match cannot rank anyone.
#
#     threshold = max(180, min(900, 0.5 * max minutes in the context))
DEFAULT_MIN_MINUTES = 900.0
SHORT_COMPETITION_SHARE = 0.5
MIN_MINUTES_FLOOR = 180.0

# A percentile among fewer than 8 peers moves in steps of 12+ points:
# not shown. 8-14 peers is shown with a "small sample" caveat.
MIN_PEERS = 8
NORMAL_PEERS = 15


def min_minutes_for(minutes: pd.Series) -> float:
    """Threshold for one context, from the minutes of its goalkeepers."""
    minutes = pd.to_numeric(minutes, errors="coerce").dropna()
    if minutes.empty:
        return DEFAULT_MIN_MINUTES
    return float(max(MIN_MINUTES_FLOOR, min(DEFAULT_MIN_MINUTES, SHORT_COMPETITION_SHARE * minutes.max())))


def context_min_minutes(
    performances: pd.DataFrame,
    competition_id: int,
    season_id: int,
) -> float:
    """Minutes threshold for one competition/season (see the rules above)."""
    context = performances[
        (performances["competition_id"] == competition_id)
        & (performances["season_id"] == season_id)
    ]
    return min_minutes_for(context["minutes"])


def peer_pool(
    performances: pd.DataFrame,
    player_name: str,
    competition_id: int,
    season_id: int,
    min_minutes: float = DEFAULT_MIN_MINUTES,
) -> pd.DataFrame:
    """
    Outros guarda-redes na mesma competition/season com minutes >=
    min_minutes -- nunca o próprio jogador (não faz sentido comparar
    alguém contra si próprio).
    """
    return performances[
        (performances["competition_id"] == competition_id)
        & (performances["season_id"] == season_id)
        & (performances["minutes"] >= min_minutes)
        & (performances["player_name"] != player_name)
    ]


def percentile_rank(value: float, peer_values: list) -> float:
    """
    Percentile rank determinístico dentro do peer group, com average-rank
    tie handling -- sem depender de numpy/scipy.

        percentile = (peers_abaixo + 0.5 * peers_empatados) / n_peers * 100

    Um jogador estritamente acima de todos os pares fica perto de 100;
    estritamente abaixo de todos fica perto de 0; empates partilham o
    percentile médio da posição em vez de desempate arbitrário. Não
    implica "melhor" nem "pior" -- é só a posição do valor entre pares,
    a leitura fica com o scout.
    """
    n = len(peer_values)
    if n == 0:
        return None
    below = sum(1 for v in peer_values if v < value)
    tied = sum(1 for v in peer_values if v == value)
    return (below + 0.5 * tied) / n * 100.0


def _tier(peer_count: int) -> str:
    if peer_count < MIN_PEERS:
        return "insufficient"
    if peer_count < NORMAL_PEERS:
        return "small"
    return "normal"


def build_benchmark(
    performances: pd.DataFrame,
    player_name: str,
    competition_id: int,
    season_id: int,
    min_minutes: float | None = None,
) -> dict:
    """
    Monta o benchmark contextual de um jogador para uma competition/season
    específica. Não resolve nomes de competição/época (isso é
    responsabilidade da camada API, que já tem esse cache).

    `available` reflete o peer pool de contexto (independente de métrica)
    -- usado pelo frontend para decidir entre mostrar a secção ou o empty
    state "Benchmark unavailable for this sample.". Cada métrica tem o
    seu próprio `peerCount`/`status`, porque métricas como sweeping têm
    missing values reais que reduzem o número de pares comparáveis nessa
    métrica especificamente, mesmo quando o contexto no geral tem pares
    suficientes.
    """
    if min_minutes is None:
        min_minutes = context_min_minutes(performances, competition_id, season_id)

    pool = peer_pool(performances, player_name, competition_id, season_id, min_minutes)
    total_peer_count = len(pool)

    target_rows = performances[
        (performances["player_name"] == player_name)
        & (performances["competition_id"] == competition_id)
        & (performances["season_id"] == season_id)
    ]
    target_row = target_rows.iloc[0] if not target_rows.empty else None

    # The player's own sample must meet the same bar as his peers: a
    # 180-minute sample is shown, never ranked.
    player_minutes = None
    if target_row is not None and not pd.isna(target_row.get("minutes")):
        player_minutes = float(target_row["minutes"])
    low_sample = player_minutes is not None and player_minutes < min_minutes

    metrics_out = []
    for key, column, label, category in BENCHMARK_METRICS:
        player_value = None
        if target_row is not None:
            raw = target_row.get(column)
            if raw is not None and not pd.isna(raw):
                player_value = float(raw)

        # A column absent from `performances` (e.g. data ingested before
        # goals prevented existed) is missing data for everyone, never 0.
        peer_values = (
            [float(v) for v in pool[column].dropna().tolist()]
            if column in pool.columns
            else []
        )
        peer_count = len(peer_values)

        if player_value is None:
            status = "no_data"
            percentile = None
        elif low_sample:
            status = "low_sample"
            percentile = None
        elif peer_count < MIN_PEERS:
            status = "insufficient"
            percentile = None
        else:
            status = _tier(peer_count)
            percentile = percentile_rank(player_value, peer_values)

        metrics_out.append(
            {
                "key": key,
                "label": label,
                "category": category,
                "value": player_value,
                "percentile": percentile,
                "peerCount": peer_count,
                "status": status,
            }
        )

    return {
        "minimumMinutes": min_minutes,
        "totalPeerCount": total_peer_count,
        "playerMinutes": player_minutes,
        "available": total_peer_count >= MIN_PEERS,
        "metrics": metrics_out,
    }
