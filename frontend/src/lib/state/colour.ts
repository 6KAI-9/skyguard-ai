/**
 * A station state's colour and its word, together: the word is the
 * colour-blind second channel and is never optional (ROADMAP §15.4).
 */
import type { StationState } from "@/components/state/Figure";

export const STATE_COLOUR: Record<StationState, string> = {
  normal: "var(--sg-state-normal)",
  watch: "var(--sg-state-watch)",
  suspicious: "var(--sg-state-suspicious)",
  critical: "var(--sg-state-critical)",
};

export const stateColour = (state: StationState | null) => (state ? STATE_COLOUR[state] : "var(--sg-state-unknown)");
export const stateWord = (state: StationState | null) => state ?? "never assessed";
export const titleCase = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);
