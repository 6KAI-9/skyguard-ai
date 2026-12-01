/**
 * The hero map's dot field (ADR-0093): India drawn as dots on land, and each
 * station as an orb of dots in its state's colour.
 *
 * Land is decided by the vendored outline (ADR-0087), never by hand. The field
 * is a staggered lon/lat grid with a small deterministic jitter, so it reads as
 * texture rather than graph paper and is identical on every render.
 */
import { INDIA_EXTENT, INDIA_OUTLINE, type MultiPolygon, type Point } from "./geometry";

/** Grid step in degrees. A chosen density, not a measurement. */
const STEP = 0.55;
const JITTER = 0.12;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));

export type LandDot = { lon: number; lat: number; x: number; y: number };
export type OrbDot = { x: number; y: number; opacity: number };

/** Even-odd ray cast over every ring, so holes and islands both come out right. */
export function insideOutline(lon: number, lat: number, geometry: MultiPolygon): boolean {
  let inside = false;
  for (const polygon of geometry.coordinates) {
    for (const ring of polygon) {
      for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const [xi, yi] = ring[i];
        const [xj, yj] = ring[j];
        if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
      }
    }
  }
  return inside;
}

/** A hash in [-1, 1) from a grid index: deterministic jitter without a random source. */
function hash(a: number, b: number): number {
  const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
  return (s - Math.floor(s)) * 2 - 1;
}

export function landDots(
  project: (lon: number, lat: number) => Point,
  geometry: MultiPolygon = INDIA_OUTLINE.geometry,
): LandDot[] {
  const dots: LandDot[] = [];
  let row = 0;
  for (let lat = INDIA_EXTENT.south; lat <= INDIA_EXTENT.north; lat += STEP, row++) {
    const offset = row % 2 ? STEP / 2 : 0;
    let col = 0;
    for (let lon = INDIA_EXTENT.west + offset; lon <= INDIA_EXTENT.east; lon += STEP, col++) {
      const jLon = lon + hash(row, col) * JITTER;
      const jLat = lat + hash(col, row) * JITTER;
      if (!insideOutline(jLon, jLat, geometry)) continue;
      const [x, y] = project(jLon, jLat);
      dots.push({ lon: jLon, lat: jLat, x, y });
    }
  }
  return dots;
}

/** A phyllotaxis disc: even coverage, centre first, fading towards the rim. */
export function orbDots(cx: number, cy: number, radius: number, count: number): OrbDot[] {
  return Array.from({ length: count }, (_, i) => {
    const r = radius * Math.sqrt((i + 0.5) / count);
    const a = i * GOLDEN_ANGLE;
    return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a), opacity: 0.95 - 0.55 * (r / radius) };
  });
}
