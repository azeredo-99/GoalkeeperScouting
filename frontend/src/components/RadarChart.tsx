interface Series {
  name: string;
  color: string;
  values: number[]; // 0-100, same order as `labels`
}

// Side room so the axis labels are never cut off.
const LABEL_ROOM = 32;

// Fixed 0-100 scale on every axis: the shape never depends on who else is
// in the chart.
export function RadarChart({
  labels,
  series,
  size = 260,
  emptyMessage = "Not enough recorded metrics for a radar in this sample.",
}: {
  labels: string[];
  series: Series[];
  size?: number;
  emptyMessage?: string;
}) {
  const hasAnyData =
    labels.length > 0 &&
    series.length > 0 &&
    series.some((s) => s.values.some((v) => Number.isFinite(v)));

  if (!hasAnyData) {
    return (
      <div
        style={{
          width: size,
          height: size,
          maxWidth: "100%",
          borderRadius: "var(--radius-md)",
          border: "1px dashed var(--color-border)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          textAlign: "center",
          padding: "var(--space-4)",
          color: "var(--color-text-tertiary)",
          fontSize: 12,
        }}
      >
        {emptyMessage}
      </div>
    );
  }

  const center = size / 2;
  const radius = size / 2 - 40;
  const angleFor = (i: number) => (Math.PI * 2 * i) / labels.length - Math.PI / 2;

  const points = (values: number[]) =>
    values
      .map((value, i) => {
        const r = (Math.max(0, Math.min(100, value)) / 100) * radius;
        const angle = angleFor(i);
        return `${center + r * Math.cos(angle)},${center + r * Math.sin(angle)}`;
      })
      .join(" ");

  const description = series
    .map((s) => `${s.name}: ${labels.map((label, i) => `${label} ${Math.round(s.values[i])}`).join(", ")}`)
    .join(". ");

  return (
    <svg
      width={size + 2 * LABEL_ROOM}
      height={size}
      viewBox={`${-LABEL_ROOM} 0 ${size + 2 * LABEL_ROOM} ${size}`}
      role="img"
      aria-label={`Percentile radar. ${description}`}
      style={{ maxWidth: "100%", height: "auto", display: "block" }}
    >
      {[0.25, 0.5, 0.75, 1].map((ratio) => (
        <polygon
          key={ratio}
          points={labels
            .map((_, i) => {
              const angle = angleFor(i);
              const r = radius * ratio;
              return `${center + r * Math.cos(angle)},${center + r * Math.sin(angle)}`;
            })
            .join(" ")}
          fill="none"
          stroke="var(--color-border)"
        />
      ))}

      {labels.map((label, i) => {
        const angle = angleFor(i);
        const lx = center + (radius + 22) * Math.cos(angle);
        const ly = center + (radius + 22) * Math.sin(angle);
        return (
          <text
            key={label}
            x={lx}
            y={ly}
            fontSize={11}
            fill="var(--color-text-secondary)"
            textAnchor="middle"
            dominantBaseline="middle"
          >
            {label}
          </text>
        );
      })}

      {series.map((s, si) => (
        <polygon
          key={`${s.name}-${si}`}
          points={points(s.values)}
          fill={s.color}
          fillOpacity={0.14}
          stroke={s.color}
          strokeWidth={1.5}
        />
      ))}
    </svg>
  );
}
