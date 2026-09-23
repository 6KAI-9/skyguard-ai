/**
 * The chart primitive's arithmetic.
 *
 * "The telemetry line never interpolates" (spec section 4): a missing reading
 * starts a new subpath, so the line has a gap exactly where the data does. It is
 * never drawn at zero — zero is a measurement, and a null is its absence
 * (ADR-0060) — and it is never bridged, which would draw a value nobody read.
 */
export type Sample = { t: number; v: number | null };

export function linePath(
  points: readonly Sample[],
  x: (t: number) => number,
  y: (v: number) => number,
): string {
  let d = "";
  let pen = false;
  let drawn = 0;
  for (const { t, v } of points) {
    if (v === null) {
      pen = false;
      continue;
    }
    d += `${pen ? "L" : "M"}${round(x(t))},${round(y(v))}`;
    pen = true;
    drawn += 1;
  }
  // A lone reading would otherwise be an invisible move; give it a round cap to draw.
  if (drawn === 1) d += "h0.01";
  return d;
}

/** The value range to scale against, with 10% headroom; null when there is nothing to scale. */
export function domainOf(values: readonly (number | null | undefined)[]): [number, number] | null {
  const present = values.filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
  if (present.length === 0) return null;
  const lo = Math.min(...present);
  const hi = Math.max(...present);
  const pad = hi === lo ? Math.max(Math.abs(hi) * 0.05, 1) : (hi - lo) * 0.1;
  return [lo - pad, hi + pad];
}

function round(value: number): number {
  return Math.round(value * 100) / 100;
}
