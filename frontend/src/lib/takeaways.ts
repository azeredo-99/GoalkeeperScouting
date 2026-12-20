import type { BenchmarkResponse, PerformanceRow } from "../api/types";
import { formatPct, formatRateP90 } from "./format";
import { sampleSize } from "../components/ContextBadge";

// Shared by the Player Profile and the Scouting Report -- both pages show
// exactly the same sentences for the same context, never duplicated logic
// that could drift apart. Each sentence states a fact about data shown
// elsewhere on the page (the sample, missing values, benchmark coverage)
// -- never a football judgement ("good", "weak", "elite"). There is no
// global comparison population, so there is no basis for an opinion, only
// for describing the evidence.
export function buildTakeaways(
  active: PerformanceRow,
  contextsCount: number,
  benchmark: BenchmarkResponse | null
): string[] {
  const takeaways: string[] = [];

  if (active.metrics.shotStopping.savePct != null) {
    takeaways.push(`Saved ${formatPct(active.metrics.shotStopping.savePct)} of shots on target in this sample.`);
  }
  const prevented = active.metrics.shotStopping.goalsPrevented;
  if (prevented != null) {
    takeaways.push(
      prevented >= 0
        ? `Conceded ${prevented.toFixed(1)} fewer goals than the chances faced would predict for an average keeper in this league.`
        : `Conceded ${Math.abs(prevented).toFixed(1)} more goals than the chances faced would predict for an average keeper in this league.`
    );
  }
  if (active.metrics.sweeping.sweeperActionsP90 != null) {
    takeaways.push(`Recorded ${formatRateP90(active.metrics.sweeping.sweeperActionsP90)} sweeping actions per 90.`);
  } else {
    takeaways.push("Sweeping data is unavailable for this sample.");
  }
  if (active.metrics.distribution.passSuccessPct != null) {
    takeaways.push(`Pass success is ${formatPct(active.metrics.distribution.passSuccessPct)}.`);
  }

  const sampleTier = sampleSize(active.minutes);
  const sampleTierLabel = sampleTier === "large" ? "strong" : sampleTier === "medium" ? "moderate" : "limited";
  takeaways.push(
    `Performance sample contains ${active.minutes != null ? active.minutes.toFixed(0) : "0"} minutes (${sampleTierLabel}).`
  );

  if (benchmark) {
    takeaways.push(
      benchmark.available
        ? `${benchmark.totalPeerCount} comparable goalkeepers have sufficient data for benchmarking.`
        : "Not enough comparable goalkeepers are available for benchmarking in this competition/season."
    );
  }

  if (contextsCount > 1) {
    takeaways.push(`${contextsCount} performance contexts are available for this goalkeeper.`);
  }

  return takeaways;
}
