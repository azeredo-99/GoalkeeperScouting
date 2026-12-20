// Honest placeholder -- the API sends no per-event locations
// (avgDistanceFromGoal/maxDistanceFromGoal are single values, not
// coordinates), so the map always shows this notice. Kept in one
// component so the Player Profile and the Scouting Report share exactly
// the same text and style.
export function SweeperMap({ height = 180 }: { height?: number }) {
  return (
    <div
      style={{
        height,
        borderRadius: "var(--radius-md)",
        border: "1px dashed var(--color-border)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        color: "var(--color-text-tertiary)",
        fontSize: 13,
        textAlign: "center",
        padding: "var(--space-4)",
      }}
    >
      Shot/location data unavailable for this sample.
    </div>
  );
}
