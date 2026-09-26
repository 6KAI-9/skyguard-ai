/**
 * Which channels an alert's "evidence each channel saw" panel lists.
 *
 * The five core channels always run, so their rows are always true. Channel F
 * (ERA5 reanalysis, ADR-0088) is in the contract's vocabulary but unenabled
 * (ADR-0089), and the API reports a silent channel as 0.0 — so a row for it
 * would read as "compared against ERA5 and agreed" when no comparison ran. It is
 * listed only when it actually carried a share of the verdict.
 */
import type { components } from "@/lib/api/generated";
import { CHANNEL_LABEL } from "./labels";

type Channel = keyof typeof CHANNEL_LABEL;
type Contribution = components["schemas"]["ChannelContribution"];

/** Channels listed only when they took part: every other channel runs on every verdict. */
const OPTIONAL: readonly Channel[] = ["reanalysis"];

export function shownChannels(contributions: readonly Contribution[] | undefined): Channel[] {
  const tookPart = new Set((contributions ?? []).map((c) => c.channel));
  return (Object.keys(CHANNEL_LABEL) as Channel[]).filter(
    (channel) => !OPTIONAL.includes(channel) || tookPart.has(channel),
  );
}
