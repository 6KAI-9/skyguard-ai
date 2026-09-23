/**
 * The XAI contribution bars (§11.3): how much each evidence channel moved the
 * fused score, heaviest first. Bars are data, so they are drawn at their
 * weight and never grown in; neutral ink, because colour is reserved for state.
 */
import type { Schemas } from "@/lib/api/client";
import { CHANNEL_LABEL, percent } from "@/lib/format/labels";

export function ContributionBars({ contributions }: { contributions: readonly Schemas["ChannelContribution"][] }) {
  const sorted = [...contributions].sort((a, b) => b.weight - a.weight);
  return (
    <ul aria-label="Channel contributions" className="grid gap-2.5">
      {sorted.map(({ channel, weight }) => (
        <li key={channel} className="grid grid-cols-[11rem_1fr_3rem] items-center gap-3 text-sm">
          <span className="text-text">{CHANNEL_LABEL[channel]}</span>
          <span className="h-2 rounded-full bg-control" aria-hidden="true">
            <span className="block h-2 rounded-full bg-text" style={{ width: `${Math.max(0, Math.min(1, weight)) * 100}%` }} />
          </span>
          <span className="text-right text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
            {percent(weight)}
          </span>
        </li>
      ))}
    </ul>
  );
}
