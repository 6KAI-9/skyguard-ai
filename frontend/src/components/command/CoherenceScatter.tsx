/**
 * Temperature against dew point over the readings the stream has delivered —
 * the thermodynamic check SkyGuard is built on (ROADMAP §4), drawn.
 *
 * Dew point can never exceed temperature, so the saturation line Td = T is the
 * edge of the physically possible: readings sit below it, and a failing
 * hygrometer can push a point onto or past it. The selected station's newest
 * reading is boxed in its state's colour. Only readings carrying both values
 * are plotted; nothing is interpolated.
 */
import type { InferenceVerdict } from "@/lib/api/client";
import { Card } from "@/components/ui/Card";
import { latestVerdict } from "@/lib/live/store";
import { stateColour } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

const W = 260;
const H = 190;
const PAD = 14;

type Pt = { t: number; td: number };

export function CoherenceScatter({ verdicts, selected }: { verdicts: readonly InferenceVerdict[]; selected: string }) {
  const points: Pt[] = [];
  for (const v of verdicts) {
    const t = v.observed.temperature;
    const td = v.derived.dew_point;
    if (t !== null && t !== undefined && td !== null && td !== undefined) points.push({ t, td });
  }
  const newest = latestVerdict(verdicts, selected);
  const mark =
    newest && newest.observed.temperature != null && newest.derived.dew_point != null
      ? { t: newest.observed.temperature, td: newest.derived.dew_point }
      : null;

  return (
    <Card label="Coherence check" className="flex flex-col">
      <p className="mb-2 text-[15px] text-text">Temperature vs dew point</p>
      {points.length === 0 ? (
        <p className="text-sm text-muted">Waiting for readings from the stream</p>
      ) : (
        <Plot points={points} mark={mark} markColour={stateColour(toStationState(newest?.anomaly.severity))} />
      )}
    </Card>
  );
}

function Plot({ points, mark, markColour }: { points: Pt[]; mark: Pt | null; markColour: string }) {
  const values = points.flatMap((p) => [p.t, p.td]);
  const lo = Math.floor(Math.min(...values) - 1);
  const hi = Math.ceil(Math.max(...values) + 1);
  const sx = (t: number) => PAD + ((t - lo) / (hi - lo)) * (W - 2 * PAD);
  const sy = (td: number) => H - PAD - ((td - lo) / (hi - lo)) * (H - 2 * PAD);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${points.length} readings plotted`}>
      <line data-saturation x1={sx(lo)} y1={sy(lo)} x2={sx(hi)} y2={sy(hi)} stroke="var(--sg-rule-strong)" strokeDasharray="3 4" />
      <text x={PAD} y={PAD - 2} fontSize={11} fill="var(--sg-muted)">Td</text>
      <text x={W - PAD} y={H - 2} fontSize={11} fill="var(--sg-muted)" textAnchor="end">T</text>
      <g fill="var(--sg-accent)" fillOpacity={0.55}>
        {points.map((p, i) => (
          <circle data-point key={i} cx={sx(p.t)} cy={sy(p.td)} r={1.6} />
        ))}
      </g>
      {mark ? (
        <g data-highlight data-t={String(mark.t)}>
          <rect x={sx(mark.t) - 9} y={sy(mark.td) - 9} width={18} height={18} fill="none" stroke="var(--sg-text)" strokeWidth={1} />
          <circle cx={sx(mark.t)} cy={sy(mark.td)} r={3.5} fill={markColour} />
        </g>
      ) : null}
    </svg>
  );
}
