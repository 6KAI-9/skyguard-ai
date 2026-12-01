/**
 * What each evidence channel saw on the selected station's newest verdict, as
 * a radar. Axes are `shownChannels`, so a silent ERA5 channel is not drawn as
 * "agreed" (ADR-0089); every axis is labelled with its channel and score.
 */
import type { InferenceVerdict } from "@/lib/api/client";
import { shownChannels } from "@/lib/format/channels";
import { CHANNEL_SHORT } from "@/lib/format/labels";

const W = 300;
const H = 132;
const CX = W / 2;
const CY = H / 2 + 4;
const R = 40;

export function EvidenceRadar({ verdict }: { verdict: InferenceVerdict | null }) {
  if (!verdict) return <p className="py-6 text-sm text-muted">Waiting for the next reading</p>;
  const axes = shownChannels(verdict.explanation.contributions);
  const at = (i: number, scale: number) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / axes.length;
    return [CX + Math.cos(a) * R * scale, CY + Math.sin(a) * R * scale] as const;
  };
  const shape = axes.map((c, i) => at(i, Math.min(Math.max(verdict.anomaly.evidence[c] ?? 0, 0), 1)).join(",")).join(" ");
  const frame = axes.map((_, i) => at(i, 1).join(",")).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible" role="img" aria-label="Evidence by channel">
      <polygon points={frame} fill="none" stroke="var(--sg-rule-strong)" />
      {axes.map((_, i) => {
        const [x, y] = at(i, 1);
        return <line key={i} x1={CX} y1={CY} x2={x} y2={y} stroke="var(--sg-rule-strong)" />;
      })}
      <polygon points={shape} fill="color-mix(in srgb, var(--sg-accent) 35%, transparent)" stroke="var(--sg-accent)" />
      {axes.map((c, i) => {
        const [x, y] = at(i, 1.25);
        const anchor = Math.abs(x - CX) < 4 ? "middle" : x > CX ? "start" : "end";
        return (
          <text key={c} data-testid="radar-axis" x={x} y={y + 3} fontSize={10.5} textAnchor={anchor} fill="var(--sg-soft)">
            {`${CHANNEL_SHORT[c]} ${(verdict.anomaly.evidence[c] ?? 0).toFixed(2)}`}
          </text>
        );
      })}
    </svg>
  );
}
