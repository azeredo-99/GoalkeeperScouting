"""
Data Coverage -- visão interna/administrativa de quanto o sistema
"sabe" por competição/época, a partir exclusivamente dos dados já em
`gk_performances`. Não é uma página voltada para o utilizador final,
não inventa nenhum número: cada contagem vem diretamente do DataFrame
já carregado (a mesma fonte que `discovery.py`/`benchmarking.py` usam).

Os limiares de status reutilizam exatamente os mesmos cortes já
validados em `benchmarking._tier` (MIN_PEERS e NORMAL_PEERS pares
comparáveis) -- não são uma escala nova inventada para esta página.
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
    Uma linha por (competition_id, season_id) realmente presente nos
    dados: total de guarda-redes com performance nesse contexto, e
    quantos atingem `min_minutes` (o mesmo limiar usado pelo Benchmark)
    -- ou seja, quantos formariam um peer pool utilizável.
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
        # Um contexto (competition_id, season_id) é sempre inteiramente
        # de uma só fonte -- os IDs sintéticos FBref nunca coincidem com
        # IDs StatsBomb (ver fbref_mapping.py). `source` reflete isso,
        # nunca inventa nada: se por alguma razão futura um contexto
        # tivesse as duas fontes, isto mostraria a primeira encontrada,
        # o que seria um sinal de que a garantia de não-mistura falhou.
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
