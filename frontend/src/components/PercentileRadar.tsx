import type { BenchmarkResponse } from "../api/types";
import { RadarChart } from "./RadarChart";

// The radar draws the benchmark percentiles the backend already returns, so
// every axis has the same fixed 0-100 scale and the shape means something
// even for one goalkeeper. Nothing is calculated here. Average distance is
// left out: it says much the same as "Outside box".
const AXES: { key: string; label: string }[] = [
  { key: "save_pct", label: "Save %" },
  { key: "goals_prevented_p90", label: "Goals prev." },
  { key: "high_ball_stop_pct", label: "High balls" },
  { key: "sweeper_actions_p90", label: "Sweeper /90" },
  { key: "sweeper_outside_box_p90", label: "Outside box" },
  { key: "pass_success_pct", label: "Pass %" },
  { key: "long_ball_pct", label: "Long ball %" },
];

const MIN_AXES = 3;

export interface RadarPlayer {
  name: string;
  color: string;
  benchmark: BenchmarkResponse | null;
}

function percentileOf(player: RadarPlayer, key: string): number | null {
  return player.benchmark?.metrics.find((m) => m.key === key)?.percentile ?? null;
}

export function PercentileRadar({ players, size = 260 }: { players: RadarPlayer[]; size?: number }) {
  // A goalkeeper with too few percentiles (small sample, few peers, or an
  // FBref sample) is named below the chart instead of being drawn at zero.
  const ranked = players.filter((p) => AXES.filter((a) => percentileOf(p, a.key) !== null).length >= MIN_AXES);
  const notDrawn = players.filter((p) => !ranked.includes(p));
  const axes = AXES.filter((a) => ranked.every((p) => percentileOf(p, a.key) !== null));
  const leftOut = ranked.length > 0 ? AXES.filter((a) => !axes.includes(a)) : [];
  const canDraw = ranked.length > 0 && axes.length >= MIN_AXES;

  return (
    <div style={{ maxWidth: 360 }}>
      <RadarChart
        labels={axes.map((a) => a.label)}
        series={
          canDraw
            ? ranked.map((p) => ({
                name: p.name,
                color: p.color,
                values: axes.map((a) => percentileOf(p, a.key) as number),
              }))
            : []
        }
        size={size}
        emptyMessage="Not enough percentiles for a radar: it needs at least three metrics ranked against peers in the same competition and season."
      />
      {canDraw && players.length > 1 && (
        <ul style={{ listStyle: "none", margin: "var(--space-2) 0 0", padding: 0, fontSize: 12 }}>
          {ranked.map((p) => (
            <li key={p.name} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 4, background: p.color, flexShrink: 0 }} />
              {p.name}
            </li>
          ))}
        </ul>
      )}
      {canDraw && (
        <p style={{ fontSize: 12, color: "var(--color-text-secondary)", margin: "var(--space-2) 0 0" }}>
          Percentile (0–100) among goalkeepers in the same competition and season. It shows style as well as
          performance: a high value is not always better.
        </p>
      )}
      {canDraw && leftOut.length > 0 && (
        <p style={{ fontSize: 12, color: "var(--color-text-secondary)", margin: "var(--space-1) 0 0" }}>
          Left out, no percentile: {leftOut.map((a) => a.label).join(", ")}.
        </p>
      )}
      {canDraw && notDrawn.length > 0 && (
        <p style={{ fontSize: 12, color: "var(--color-warning)", margin: "var(--space-1) 0 0" }}>
          Not drawn, not enough percentiles in this sample: {notDrawn.map((p) => p.name).join(", ")}.
        </p>
      )}
    </div>
  );
}
