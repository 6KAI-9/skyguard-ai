"use client";

/**
 * One station on the map: a dot in its state's ink, a ring when it is not
 * normal, its handle beside it, and a link to its page.
 *
 * Emphasis is weight and scale, never light (spec section 4): a critical station
 * sends out an expanding ring that thins as it grows. An unassessed station is a
 * hollow grey dot — shape as the second channel, as `StateDot` does — so it can
 * never be read as a healthy one on a monochrome projector.
 */
import { motion } from "motion/react";
import Link from "next/link";
import type { StationState } from "@/components/state/Figure";

const INK: Record<StationState, string> = {
  normal: "var(--sg-state-normal)",
  watch: "var(--sg-state-watch)",
  suspicious: "var(--sg-state-suspicious)",
  critical: "var(--sg-state-critical)",
};

type Props = {
  id: string;
  name: string;
  state: StationState | null;
  x: number;
  y: number;
  /** Divides stroke and type sizes so they stay constant while the map zooms. */
  zoom: number;
  /**
   * Screen pixels per viewBox unit at zoom 1: the scale the browser applied to
   * fit the map's viewBox into its panel. Without it every size below is in
   * viewBox units and shrinks with the panel; with it, `px(13)` is 13 pixels.
   */
  renderScale?: number;
  reducedMotion: boolean;
  /** Which side of the dot the handle sits, so neighbouring labels do not collide. */
  labelSide?: "left" | "right";
};

export function StationMarker({
  id,
  name,
  state,
  x,
  y,
  zoom,
  renderScale = 1,
  reducedMotion,
  labelSide = "right",
}: Props) {
  const ink = state ? INK[state] : "var(--sg-state-unknown)";
  const label = `${id} ${name}, ${state ?? "never assessed"}`;
  const px = (value: number) => value / (zoom * renderScale);

  return (
    // A Next Link, not a bare <a>: a full-page navigation would drop the live
    // store, the socket and the query cache (code review, P8).
    <Link href={`/stations/${id}`} role="link" aria-label={label} className="sg-marker">
      <title>{label}</title>
      {state === "critical" && !reducedMotion ? (
        <motion.circle
          cx={x}
          cy={y}
          fill="none"
          stroke={ink}
          initial={{ r: px(6), strokeWidth: px(2.5), opacity: 0.9 }}
          animate={{ r: px(22), strokeWidth: px(0.5), opacity: 0 }}
          transition={{ duration: 1.6, repeat: Infinity, ease: "easeOut" }}
        />
      ) : null}
      {state && state !== "normal" ? (
        // Shape is the second channel: watch is a dashed ring, suspicious a solid
        // one, critical a solid one that also pulses. Watch and suspicious inks
        // come out close under deuteranopia (ADR-0081).
        <circle
          data-ring={id}
          cx={x}
          cy={y}
          r={px(9)}
          fill="none"
          stroke={ink}
          strokeWidth={px(1.5)}
          strokeDasharray={state === "watch" ? `${px(3)} ${px(2.5)}` : undefined}
        />
      ) : null}
      <circle
        cx={x}
        cy={y}
        r={px(5)}
        fill={state ? ink : "var(--sg-canvas)"}
        stroke={state ? "var(--sg-canvas)" : "var(--sg-rule-strong)"}
        strokeWidth={px(1.25)}
      />
      {/* A generous invisible target: a 10px dot is too small to hit on a projector remote. */}
      <circle cx={x} cy={y} r={px(14)} fill="transparent" />
      <text
        x={labelSide === "right" ? x + px(10) : x - px(10)}
        y={y + px(4)}
        textAnchor={labelSide === "right" ? "start" : "end"}
        fontSize={px(13)}
        fontWeight={500}
        fill="var(--sg-text)"
        style={{ fontVariantNumeric: "tabular-nums" }}
      >
        {id}
      </text>
    </Link>
  );
}
