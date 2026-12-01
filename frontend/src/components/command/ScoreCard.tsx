/**
 * The selected station's newest anomaly score, as a figure and a bar to 1.0.
 * Shown only from a verdict that arrived: before one, it says it is waiting.
 */
import type { InferenceVerdict } from "@/lib/api/client";
import { Card } from "@/components/ui/Card";
import { formatIstClock } from "@/lib/format/time";
import { stateColour } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

export function ScoreCard({ stationId, verdict }: { stationId: string; verdict: InferenceVerdict | null }) {
  const label = `Anomaly score · ${stationId}`;
  if (!verdict) {
    return (
      <Card label={label}>
        <p className="text-sm text-muted">Waiting for the next reading from {stationId}</p>
      </Card>
    );
  }
  const score = verdict.anomaly.score;
  const fill = verdict.anomaly.flagged ? stateColour(toStationState(verdict.anomaly.severity)) : "var(--sg-accent)";
  return (
    <Card label={label} aside={<span>{formatIstClock(verdict.timestamp)} IST</span>}>
      <div className="flex items-baseline justify-between text-lg tabular-nums">
        <span className="text-text">{score.toFixed(2)}</span>
        <span className="text-sm text-muted">1.0</span>
      </div>
      <div
        role="meter"
        aria-label="Anomaly score"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={Number(score.toFixed(2))}
        className="mt-3 h-1 rounded-full bg-control"
      >
        <div className="h-1 rounded-full" style={{ width: `${Math.min(score, 1) * 100}%`, background: fill }} />
      </div>
    </Card>
  );
}
