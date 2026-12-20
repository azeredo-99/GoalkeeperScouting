// Presentation formatting only -- mirrors gk_scouting.presentation (never
// recalculates a metric, only decides how a computed value is shown).
// NaN/null never becomes "0".

export const NO_ACTIONS_LABEL = "N/A — no recorded actions";

export function formatMetric(
  value: number | null | undefined,
  decimals = 1,
  suffix = "",
  empty = "N/A"
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return empty;
  return `${value.toFixed(decimals)}${suffix}`;
}

export const formatPct = (v: number | null | undefined, empty = "N/A") =>
  formatMetric(v, 1, "%", empty);

export const formatCount = (v: number | null | undefined, empty = "N/A") =>
  formatMetric(v, 0, "", empty);

export const formatRateP90 = (v: number | null | undefined, empty = "N/A") =>
  formatMetric(v, 2, "", empty);

// Signed, so "+1.20" reads as better than average and "-0.80" as worse.
export function formatSigned(value: number | null | undefined, decimals = 2, empty = "N/A"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return empty;
  const fixed = value.toFixed(decimals);
  return value > 0 ? `+${fixed}` : fixed;
}

export const GOALS_PREVENTED_HINT =
  "Expected goals from the on-target shots faced (StatsBomb xG, calibrated to this competition and season), minus goals conceded. Positive = fewer goals than an average goalkeeper in this league would concede. Penalties excluded. Not post-shot xG.";

export const HIGH_BALLS_HINT =
  "Opponent crosses and high passes (set pieces included) that ended inside this goalkeeper's penalty area while he was on the pitch.";

export const SWEEPER_NO_SUCCESS_NOTE =
  "StatsBomb only records a sweeper action when the keeper wins it (claim or clear), so there is no success rate.";

export function formatSaveRange(range: [number, number] | null | undefined): string {
  if (!range) return "";
  return ` 90% range ${range[0].toFixed(0)}–${range[1].toFixed(0)}%.`;
}

export const formatDistance = (v: number | null | undefined, empty = "N/A") =>
  formatMetric(v, 1, " yd", empty);

export function formatMarketValue(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "N/A";
  if (value >= 1_000_000) {
    const millions = value / 1_000_000;
    return millions >= 10 ? `€${millions.toFixed(0)}M` : `€${millions.toFixed(1)}M`;
  }
  if (value >= 1_000) return `€${(value / 1_000).toFixed(0)}K`;
  return `€${value.toFixed(0)}`;
}

export function contextLabel(competitionName: string, seasonName: string): string {
  return `${competitionName} · ${seasonName}`;
}

// A player may have no market match or no current club on record --
// neither case is missing data caused by an error; it is information we
// do not have. We never invent a club.
export const NO_CLUB_LABEL = "No current club";

export function formatClub(club: string | null | undefined): string {
  return club ?? NO_CLUB_LABEL;
}
