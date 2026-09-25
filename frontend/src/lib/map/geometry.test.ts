import { describe, expect, it } from "vitest";
import { catchmentCells, createProjection, graticule, INDIA_EXTENT, INDIA_OUTLINE, outlinePath } from "./geometry";

describe("createProjection", () => {
  const { project } = createProjection(800, 900);

  it("puts north up and east right", () => {
    const [xDelhi, yDelhi] = project(77.1, 28.57);
    const [xChennai, yChennai] = project(80.17, 12.99);
    expect(yDelhi).toBeLessThan(yChennai);
    expect(xChennai).toBeGreaterThan(xDelhi);
  });

  it("keeps the whole extent inside the viewport", () => {
    const corners: [number, number][] = [
      [INDIA_EXTENT.west, INDIA_EXTENT.south],
      [INDIA_EXTENT.east, INDIA_EXTENT.north],
      [INDIA_EXTENT.west, INDIA_EXTENT.north],
      [INDIA_EXTENT.east, INDIA_EXTENT.south],
    ];
    for (const [lon, lat] of corners) {
      const [x, y] = project(lon, lat);
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(800);
      expect(y).toBeGreaterThanOrEqual(0);
      expect(y).toBeLessThanOrEqual(900);
    }
  });

  it("scales a degree of longitude by cos(latitude), so India is not stretched sideways", () => {
    const [x0] = project(70, 22);
    const [x1] = project(71, 22);
    const [, y0] = project(70, 22);
    const [, y1] = project(70, 23);
    expect((x1 - x0) / (y0 - y1)).toBeCloseTo(Math.cos((22 * Math.PI) / 180), 5);
  });
});

describe("graticule", () => {
  it("covers the extent on the requested step and nothing outside it", () => {
    const dots = graticule(2);
    expect(dots.every((d) => d.lon >= INDIA_EXTENT.west && d.lon <= INDIA_EXTENT.east)).toBe(true);
    expect(dots.every((d) => d.lat >= INDIA_EXTENT.south && d.lat <= INDIA_EXTENT.north)).toBe(true);
    expect(dots.length).toBeGreaterThan(100);
  });
});

describe("catchmentCells", () => {
  it("returns one closed cell per station, in input order", () => {
    const cells = catchmentCells([[100, 100], [700, 100], [400, 800]], 800, 900);
    expect(cells).toHaveLength(3);
    cells.forEach((path) => expect(path).toMatch(/^M.*Z$/));
  });

  it("gives a lone station the whole viewport", () => {
    expect(catchmentCells([[400, 450]], 800, 900)).toHaveLength(1);
  });

  it("draws nothing for an empty network rather than throwing", () => {
    expect(catchmentCells([], 800, 900)).toEqual([]);
  });
});

describe("outlinePath", () => {
  const { project } = createProjection(800, 900);
  const square = {
    type: "MultiPolygon" as const,
    coordinates: [
      [[[70, 20], [71, 20], [71, 21], [70, 20]]],
      [[[80, 10], [81, 10], [81, 11], [80, 10]], [[80.2, 10.2], [80.4, 10.2], [80.4, 10.4], [80.2, 10.2]]],
    ],
  };

  it("draws one closed subpath per ring, holes included, through the map's projection", () => {
    const path = outlinePath(square, project);
    expect(path.match(/M/g)).toHaveLength(3);
    expect(path.match(/Z/g)).toHaveLength(3);
    const [x, y] = project(70, 20);
    expect(path.startsWith(`M${x.toFixed(1)},${y.toFixed(1)}`)).toBe(true);
  });
});

describe("INDIA_OUTLINE", () => {
  it("is the vendored India feature, inside the map's extent", () => {
    expect(INDIA_OUTLINE.properties.name).toBe("India");
    const points = INDIA_OUTLINE.geometry.coordinates.flat(2);
    expect(points.length).toBeGreaterThan(1000);
    for (const [lon, lat] of points) {
      expect(lon).toBeGreaterThanOrEqual(INDIA_EXTENT.west);
      expect(lon).toBeLessThanOrEqual(INDIA_EXTENT.east);
      expect(lat).toBeGreaterThanOrEqual(INDIA_EXTENT.south);
      expect(lat).toBeLessThanOrEqual(INDIA_EXTENT.north);
    }
  });
});
