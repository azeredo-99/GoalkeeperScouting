import type { PerformanceRow } from "../api/types";

// Discover represents the goalkeeper as an entity, not a performance row
// -- a player with several competitions/seasons appears once, with the
// sample with the most minutes as the representative one. The other
// contexts do not disappear: they stay available on the Profile, they
// just don't duplicate the result here.
export interface PlayerEntity {
  playerName: string;
  primary: PerformanceRow;
  contexts: PerformanceRow[];
}

export function pickPrimaryContext(rows: PerformanceRow[]): PerformanceRow {
  return [...rows].sort((a, b) => (b.minutes ?? 0) - (a.minutes ?? 0))[0];
}

export function groupByPlayer(rows: PerformanceRow[]): PlayerEntity[] {
  const order: string[] = [];
  const map = new Map<string, PerformanceRow[]>();
  for (const row of rows) {
    if (!map.has(row.playerName)) {
      order.push(row.playerName);
      map.set(row.playerName, []);
    }
    map.get(row.playerName)!.push(row);
  }
  return order.map((playerName) => {
    const contexts = map.get(playerName)!;
    return { playerName, primary: pickPrimaryContext(contexts), contexts };
  });
}
