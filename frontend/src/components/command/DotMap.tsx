"use client";

/**
 * The Command Centre's hero map (ADR-0093): India as a field of dots, each
 * station an orb of dots in its state's colour, the selected station framed.
 *
 * Everything is computed locally from the vendored outline (ADR-0087) — no tiles,
 * no network. Brightness follows severity: a normal orb is small and quiet, a
 * critical one is the largest and the only one that pulses (and not at all
 * under reduced motion, via `.sg-pulse`). A station nothing has assessed is a
 * hollow grey ring, never a green orb. Each station is a button named with its
 * state in words; hover or focus shows its card.
 */
import { useState, type KeyboardEvent } from "react";
import type { InferenceVerdict, StationSummary } from "@/lib/api/client";
import type { StationState } from "@/components/state/Figure";
import { createProjection, INDIA_OUTLINE, outlinePath } from "@/lib/map/geometry";
import { landDots, orbDots } from "@/lib/map/dots";
import { stateColour, stateWord } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";
import { StationCard } from "./StationCard";

const WIDTH = 640;
const HEIGHT = 600;
const { project } = createProjection(WIDTH, HEIGHT);
const LAND = landDots(project);
const OUTLINE = outlinePath(INDIA_OUTLINE.geometry, project);

/** The view is fitted to the land itself, not the generous extent, so India fills its frame. */
const PAD = 34;
const VIEW = (() => {
  const xs = LAND.map((d) => d.x);
  const ys = LAND.map((d) => d.y);
  const x = Math.min(...xs) - PAD;
  const y = Math.min(...ys) - PAD;
  return { x, y, w: Math.max(...xs) + PAD - x, h: Math.max(...ys) + PAD - y };
})();

/** Orb radius and dot count by state, in viewBox units. Chosen sizes, not measurements. */
const ORB: Record<StationState, { r: number; n: number }> = {
  normal: { r: 15, n: 48 },
  watch: { r: 18, n: 60 },
  suspicious: { r: 20, n: 70 },
  critical: { r: 22, n: 84 },
};
const FRAME = 26;
/** Hit-area extents in viewBox units: orb radius plus margin, and orb plus label. */
const HIT_ORB = 28;
const HIT_LABEL = 84;

type Props = {
  stations: readonly StationSummary[];
  latest: Readonly<Record<string, InferenceVerdict | null>>;
  selected: string;
  onSelect: (id: string) => void;
};

export function DotMap({ stations, latest, selected, onSelect }: Props) {
  const [hovered, setHovered] = useState<string | null>(null);
  const hoveredStation = stations.find((s) => s.id === hovered) ?? null;

  return (
    <div className="relative h-full w-full">
      <svg viewBox={`${VIEW.x} ${VIEW.y} ${VIEW.w} ${VIEW.h}`} className="h-full w-full" preserveAspectRatio="xMidYMid meet">
        <path data-outline d={OUTLINE} fill="none" stroke="var(--sg-rule)" strokeWidth={0.6} />
        <g aria-hidden="true" fill="var(--sg-map-dot)" fillOpacity={0.72}>
          {LAND.map((d, i) => (
            <circle key={i} cx={d.x.toFixed(1)} cy={d.y.toFixed(1)} r={1.55} />
          ))}
        </g>
        {stations.map((s) => {
          const [x, y] = project(s.longitude, s.latitude);
          const state = toStationState(s.status);
          const isSelected = s.id === selected;
          const select = () => onSelect(s.id);
          const onKeyDown = (e: KeyboardEvent) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              select();
            }
          };
          const leftLabel = labelGoesLeft(s, stations);
          return (
            <g
              key={s.id}
              role="button"
              tabIndex={0}
              aria-label={`${s.id} ${s.name}, ${stateWord(state)}`}
              aria-pressed={isSelected}
              className="sg-marker cursor-pointer"
              onClick={select}
              onKeyDown={onKeyDown}
              onPointerEnter={() => setHovered(s.id)}
              onPointerLeave={() => setHovered((h) => (h === s.id ? null : h))}
              onFocus={() => setHovered(s.id)}
              onBlur={() => setHovered((h) => (h === s.id ? null : h))}
            >
              {/* One hit area over the orb and its label: a click anywhere on the
                  station, including the gap between them, selects it. */}
              <rect
                x={leftLabel ? x - HIT_LABEL : x - HIT_ORB}
                y={y - HIT_ORB}
                width={HIT_LABEL + HIT_ORB}
                height={HIT_ORB * 2}
                fill="transparent"
              />
              <Orb x={x} y={y} state={state} />
              {isSelected ? (
                <rect
                  data-selection-frame
                  x={x - FRAME / 2 - 6}
                  y={y - FRAME / 2 - 6}
                  width={FRAME + 12}
                  height={FRAME + 12}
                  fill="none"
                  stroke="var(--sg-selection)"
                  strokeWidth={1.2}
                />
              ) : null}
              <text
                x={leftLabel ? x - 24 : x + 24}
                y={y + 4}
                textAnchor={leftLabel ? "end" : "start"}
                fontSize={12}
                fill={isSelected ? "var(--sg-selection)" : "var(--sg-muted)"}
              >
                {s.id}
              </text>
            </g>
          );
        })}
      </svg>
      {hoveredStation ? (
        <div
          className="pointer-events-none absolute z-10"
          style={cardPosition(...project(hoveredStation.longitude, hoveredStation.latitude))}
        >
          <StationCard station={hoveredStation} verdict={latest[hoveredStation.id] ?? null} />
        </div>
      ) : null}
      <p className="absolute bottom-2 right-3 text-[10px] text-muted">
        Boundary: Natural Earth, India point-of-view
      </p>
    </div>
  );
}

function Orb({ x, y, state }: { x: number; y: number; state: StationState | null }) {
  if (!state) {
    return (
      <g>
        <circle cx={x} cy={y} r={14} fill="transparent" />
        <circle cx={x} cy={y} r={6} fill="none" stroke="var(--sg-state-unknown)" strokeWidth={1.5} />
      </g>
    );
  }
  const { r, n } = ORB[state];
  const colour = stateColour(state);
  return (
    <g>
      <circle cx={x} cy={y} r={r + 2} fill="transparent" />
      <g fill={colour}>
        {orbDots(x, y, r, n).map((d, i) => (
          <circle key={i} cx={d.x} cy={d.y} r={1.25} fillOpacity={d.opacity} />
        ))}
      </g>
      <circle cx={x} cy={y} r={3.2} fill={colour} />
      {state === "critical" ? (
        <circle className="sg-pulse" cx={x} cy={y} r={r * 0.6} fill="none" stroke={colour} strokeWidth={2} />
      ) : null}
    </g>
  );
}

/**
 * A label goes left of its orb near the east edge, or when another station sits
 * just to its right on the same line — otherwise neighbours' labels collide
 * (Bangalore and Madras are a label's width apart).
 */
function labelGoesLeft(s: StationSummary, all: readonly StationSummary[]): boolean {
  const [x, y] = project(s.longitude, s.latitude);
  if (x > VIEW.x + VIEW.w * 0.62) return true;
  return all.some((o) => {
    if (o.id === s.id) return false;
    const [ox, oy] = project(o.longitude, o.latitude);
    return ox > x && ox - x < HIT_LABEL + 10 && Math.abs(oy - y) < 24;
  });
}

/** Beside the station, flipped to its left past the map's middle so it stays in frame. */
function cardPosition(x: number, y: number) {
  const left = ((x - VIEW.x) / VIEW.w) * 100;
  const top = Math.min(Math.max(((y - VIEW.y) / VIEW.h) * 100, 4), 70);
  return left > 55
    ? { right: `${100 - left + 4}%`, top: `${top}%` }
    : { left: `${left + 4}%`, top: `${top}%` };
}
