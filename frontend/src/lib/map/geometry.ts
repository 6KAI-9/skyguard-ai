/**
 * The map's geometry, computed here from our own registry — no tiles, no
 * network (ROADMAP section 3, section 15.3).
 *
 * The projection is equirectangular with longitude compressed by cos(22°),
 * India's middle latitude, which keeps the country's proportions honest at this
 * scale without a projection library. Catchment cells are a Voronoi tessellation
 * over the stations: "the area this station speaks for", a regions reading that
 * makes no claim about any border (spec section 3).
 */
import { Delaunay } from "d3-delaunay";

/** India's extent, generous on every side — the envelope P8.1's boundary manifest asserts. */
export const INDIA_EXTENT = { west: 67, east: 98.5, south: 6, north: 38 } as const;

const COMPRESSION = Math.cos((22 * Math.PI) / 180);

export type Point = [number, number];

export function createProjection(width: number, height: number) {
  const spanX = (INDIA_EXTENT.east - INDIA_EXTENT.west) * COMPRESSION;
  const spanY = INDIA_EXTENT.north - INDIA_EXTENT.south;
  const scale = Math.min(width / spanX, height / spanY);
  const offsetX = (width - spanX * scale) / 2;
  const offsetY = (height - spanY * scale) / 2;

  return {
    scale,
    project(lon: number, lat: number): Point {
      return [
        offsetX + (lon - INDIA_EXTENT.west) * COMPRESSION * scale,
        offsetY + (INDIA_EXTENT.north - lat) * scale,
      ];
    },
  };
}

export function graticule(step: number): { lon: number; lat: number }[] {
  const dots: { lon: number; lat: number }[] = [];
  for (let lat = Math.ceil(INDIA_EXTENT.south / step) * step; lat <= INDIA_EXTENT.north; lat += step) {
    for (let lon = Math.ceil(INDIA_EXTENT.west / step) * step; lon <= INDIA_EXTENT.east; lon += step) {
      dots.push({ lon, lat });
    }
  }
  return dots;
}

export function catchmentCells(points: readonly Point[], width: number, height: number): string[] {
  if (points.length === 0) return [];
  const voronoi = Delaunay.from(points).voronoi([0, 0, width, height]);
  return points.map((_, i) => voronoi.renderCell(i));
}
