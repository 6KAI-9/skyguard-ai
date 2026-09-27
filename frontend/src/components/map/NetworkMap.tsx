"use client";

/**
 * The network map: India's extent, the stations, and the area each speaks for.
 *
 * Everything here is computed locally (ADR-0078) — no tiles, no network. Three
 * layers, bottom to top:
 *
 * 1. **Catchment cells**, a Voronoi tessellation tinted by each station's state
 *    at low opacity. An unassessed station's cell is left untinted.
 * 2. **The graticule**, a dim dot grid, with a second, brighter copy masked by
 *    one circle that follows the cursor. The reveal changes brightness only,
 *    never hue, and only the mask moves per frame — no dot is recomputed
 *    (spec section 3; section 15.3's performance risk from a second direction).
 * 3. **Markers**, links to each station's page.
 *
 * The camera pans by drag and zooms by wheel or by the controls, on springs so
 * it settles rather than stopping dead; under reduced motion it moves directly
 * and the reveal is off.
 *
 * India's outline (ADR-0087) is vendored from Natural Earth's India point-of-view
 * edition: a faint land tint beneath the cells, the cells clipped to it, and a
 * hairline boundary above them. It is the only border drawn.
 */
import {
  motion,
  type MotionValue,
  useMotionValue,
  useReducedMotion,
  useSpring,
} from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { StationSummary } from "@/lib/api/client";
import {
  catchmentCells,
  createProjection,
  graticule,
  INDIA_OUTLINE,
  outlinePath,
} from "@/lib/map/geometry";
import { toStationState } from "@/lib/state/severity";
import type { StationState } from "@/components/state/Figure";
import { StationMarker } from "./StationMarker";

const WIDTH = 800;
const HEIGHT = 900;
const MIN_ZOOM = 1;
const MAX_ZOOM = 6;
/** Reveal radius in viewBox units at zoom 1. A chosen size, not a measurement. */
const REVEAL_RADIUS = 110;
const SPRING = { stiffness: 170, damping: 26 };

const TINT: Record<StationState, string> = {
  normal: "var(--sg-state-normal)",
  watch: "var(--sg-state-watch)",
  suspicious: "var(--sg-state-suspicious)",
  critical: "var(--sg-state-critical)",
};

const { project } = createProjection(WIDTH, HEIGHT);
const DOTS = graticule(1).map(({ lon, lat }) => project(lon, lat));
/** Projected once: the outline never moves in viewBox space, only the camera does. */
const OUTLINE = outlinePath(INDIA_OUTLINE.geometry, project);

export function NetworkMap({ stations }: { stations: readonly StationSummary[] }) {
  const reducedMotion = useReducedMotion() ?? false;
  const svgRef = useRef<SVGSVGElement>(null);
  const [zoom, setZoom] = useState(1);
  // Screen pixels per viewBox unit: the viewBox is fitted into the panel
  // (preserveAspectRatio "meet"), so the smaller axis ratio is the one applied.
  // Markers divide by it so their type and hit targets are sized in pixels.
  const [renderScale, setRenderScale] = useState(1);
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width > 0 && height > 0) setRenderScale(Math.min(width / WIDTH, height / HEIGHT));
    });
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);
  const [cursor, setCursor] = useState<[number, number] | null>(null);
  const [grabbing, setGrabbing] = useState(false);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);

  const panX = useMotionValue(0);
  const panY = useMotionValue(0);
  const scale = useMotionValue(1);
  const springX = useSpring(panX, SPRING);
  const springY = useSpring(panY, SPRING);
  const springScale = useSpring(scale, SPRING);

  const placed = useMemo(() => {
    const points = stations.map((s) => project(s.longitude, s.latitude));
    return stations.map((s, i) => ({
      station: s,
      state: toStationState(s.status),
      point: points[i],
      labelSide: labelSideFor(points[i], points),
    }));
  }, [stations]);
  const cells = useMemo(() => catchmentCells(placed.map((p) => p.point), WIDTH, HEIGHT), [placed]);

  /** Client pixels to viewBox units. */
  const toViewBox = (clientX: number, clientY: number): [number, number] => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return [0, 0];
    return [((clientX - rect.left) / rect.width) * WIDTH, ((clientY - rect.top) / rect.height) * HEIGHT];
  };

  const camera = useMemo(() => ({ panX, panY, scale }), [panX, panY, scale]);
  const zoomTo = (next: number, point: [number, number]) => setZoom(applyZoom(camera, next, point));

  // A native, non-passive listener: React's onWheel cannot stop the page scrolling.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = svg.getBoundingClientRect();
      const point: [number, number] = [
        ((event.clientX - rect.left) / rect.width) * WIDTH,
        ((event.clientY - rect.top) / rect.height) * HEIGHT,
      ];
      setZoom(applyZoom(camera, camera.scale.get() * Math.exp(-event.deltaY * 0.0015), point));
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [camera]);

  const onPointerDown = (event: React.PointerEvent) => {
    drag.current = { x: event.clientX, y: event.clientY, moved: false };
  };
  const onPointerMove = (event: React.PointerEvent) => {
    const [vx, vy] = toViewBox(event.clientX, event.clientY);
    if (!reducedMotion) setCursor([(vx - panX.get()) / scale.get(), (vy - panY.get()) / scale.get()]);
    if (!drag.current) return;
    const [dx, dy] = [event.clientX - drag.current.x, event.clientY - drag.current.y];
    if (!drag.current.moved && Math.hypot(dx, dy) <= 4) return;
    if (!drag.current.moved) setGrabbing(true);
    drag.current.moved = true;
    const rect = svgRef.current!.getBoundingClientRect();
    panX.set(panX.get() + (dx / rect.width) * WIDTH);
    panY.set(panY.get() + (dy / rect.height) * HEIGHT);
    drag.current.x = event.clientX;
    drag.current.y = event.clientY;
  };
  const endDrag = () => {
    setGrabbing(false);
    // Keep the flag alive for the click that ends a drag, then clear it.
    setTimeout(() => (drag.current = null), 0);
  };
  const onClickCapture = (event: React.MouseEvent) => {
    if (drag.current?.moved) event.preventDefault();
  };

  const centre: [number, number] = [WIDTH / 2, HEIGHT / 2];

  return (
    <figure className="relative m-0 flex h-full flex-col">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="min-h-0 w-full flex-1 touch-none select-none"
        style={{ cursor: grabbing ? "grabbing" : "grab" }}
        role="group"
        aria-label="Station network map"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerLeave={() => {
          endDrag();
          setCursor(null);
        }}
        onClickCapture={onClickCapture}
      >
        <defs>
          {/* Mask luminance only — these stops are never painted. */}
          <radialGradient id="sg-reveal-falloff">
            <stop offset="0%" stopColor="var(--sg-text)" />
            <stop offset="100%" stopColor="var(--sg-stage)" />
          </radialGradient>
          <clipPath id="sg-india">
            <path d={OUTLINE} clipRule="evenodd" />
          </clipPath>
          <mask id="sg-reveal" maskUnits="userSpaceOnUse">
            {cursor ? (
              <circle cx={cursor[0]} cy={cursor[1]} r={REVEAL_RADIUS / zoom} fill="url(#sg-reveal-falloff)" />
            ) : null}
          </mask>
        </defs>

        <motion.g
          style={{
            x: reducedMotion ? panX : springX,
            y: reducedMotion ? panY : springY,
            scale: reducedMotion ? scale : springScale,
            transformOrigin: "0px 0px",
          }}
        >
          <path
            aria-hidden="true"
            pointerEvents="none"
            d={OUTLINE}
            fillRule="evenodd"
            fill="var(--sg-text)"
            fillOpacity={0.03}
          />
          <g aria-hidden="true" pointerEvents="none" clipPath="url(#sg-india)">
            {cells.map((path, i) => {
              const { station, state } = placed[i];
              return (
                <path
                  key={station.id}
                  data-cell={station.id}
                  d={path}
                  fill={state ? TINT[state] : "none"}
                  fillOpacity={state ? 0.07 : undefined}
                  stroke="var(--sg-rule)"
                  strokeWidth={1 / zoom}
                />
              );
            })}
          </g>
          <path
            data-outline
            aria-hidden="true"
            pointerEvents="none"
            d={OUTLINE}
            fillRule="evenodd"
            fill="none"
            stroke="var(--sg-rule-strong)"
            strokeWidth={1.2 / zoom}
            strokeLinejoin="round"
          />

          <g aria-hidden="true" pointerEvents="none" fill="var(--sg-rule-strong)" opacity={0.35}>
            {DOTS.map(([dx, dy]) => (
              <circle key={`${dx},${dy}`} cx={dx} cy={dy} r={1.1 / zoom} />
            ))}
          </g>
          {cursor ? (
            <g aria-hidden="true" pointerEvents="none" fill="var(--sg-text)" mask="url(#sg-reveal)">
              {DOTS.map(([dx, dy]) => (
                <circle key={`${dx},${dy}`} cx={dx} cy={dy} r={1.4 / zoom} />
              ))}
            </g>
          ) : null}

          {placed.map(({ station, state, point, labelSide }) => (
            <StationMarker
              key={station.id}
              id={station.id}
              name={station.name}
              state={state}
              x={point[0]}
              y={point[1]}
              zoom={zoom}
              renderScale={renderScale}
              reducedMotion={reducedMotion}
              labelSide={labelSide}
            />
          ))}
        </motion.g>
      </svg>

      <div className="absolute right-3 top-3 flex flex-col gap-1">
        <MapButton label="Zoom in" onClick={() => zoomTo(scale.get() * 1.5, centre)}>
          +
        </MapButton>
        <MapButton label="Zoom out" onClick={() => zoomTo(scale.get() / 1.5, centre)}>
          −
        </MapButton>
        <MapButton label="Reset view" onClick={() => zoomTo(MIN_ZOOM, centre)}>
          ⤢
        </MapButton>
      </div>

      <figcaption className="px-4 pb-3 text-xs text-muted">
        Cells show the area each station speaks for. Boundary: Natural Earth, India point-of-view
        edition (public domain).
      </figcaption>
    </figure>
  );
}

/** Room a right-hand handle needs, in viewBox units at zoom 1. A layout constant. */
const LABEL_ROOM = { width: 90, height: 16 };

/** A handle goes left when another station sits in the space it would occupy on the right. */
function labelSideFor([x, y]: [number, number], all: readonly [number, number][]): "left" | "right" {
  const crowded = all.some(
    ([ox, oy]) => ox > x && ox - x < LABEL_ROOM.width && Math.abs(oy - y) < LABEL_ROOM.height,
  );
  return crowded ? "left" : "right";
}

type Camera = { panX: MotionValue<number>; panY: MotionValue<number>; scale: MotionValue<number> };

/** Zoom about a viewBox point, keeping that point fixed; returns the clamped zoom. */
function applyZoom(camera: Camera, next: number, [vx, vy]: [number, number]): number {
  const clamped = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, next));
  const k = clamped / camera.scale.get();
  camera.panX.set(clamped === MIN_ZOOM ? 0 : vx - (vx - camera.panX.get()) * k);
  camera.panY.set(clamped === MIN_ZOOM ? 0 : vy - (vy - camera.panY.get()) * k);
  camera.scale.set(clamped);
  return clamped;
}

function MapButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className="h-8 w-8 rounded-full border border-rule bg-surface text-sm text-text hover:border-rule-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      {children}
    </button>
  );
}
