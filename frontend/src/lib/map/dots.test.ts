import { describe, expect, it } from "vitest";
import { createProjection, INDIA_OUTLINE } from "./geometry";
import { insideOutline, landDots, orbDots } from "./dots";

const geometry = INDIA_OUTLINE.geometry;

describe("insideOutline", () => {
  it("places New Delhi inside India", () => {
    expect(insideOutline(77.1, 28.6, geometry)).toBe(true);
  });

  it("places Lahore outside India", () => {
    expect(insideOutline(74.3, 31.5, geometry)).toBe(false);
  });

  it("places open sea outside India", () => {
    expect(insideOutline(70, 10, geometry)).toBe(false);
  });
});

describe("landDots", () => {
  const { project } = createProjection(640, 600);

  it("is the same field every time, so the map never shimmers between renders", () => {
    expect(landDots(project)).toEqual(landDots(project));
  });

  it("only puts dots on land", () => {
    for (const dot of landDots(project)) expect(insideOutline(dot.lon, dot.lat, geometry)).toBe(true);
  });

  it("is dense enough to read as a country and sparse enough to stay an SVG", () => {
    const n = landDots(project).length;
    expect(n).toBeGreaterThan(600);
    expect(n).toBeLessThan(3000);
  });
});

describe("orbDots", () => {
  it("returns the asked-for number of dots within the radius, brightest at the centre", () => {
    const dots = orbDots(100, 100, 20, 40);
    expect(dots).toHaveLength(40);
    for (const d of dots) expect(Math.hypot(d.x - 100, d.y - 100)).toBeLessThanOrEqual(20 + 1e-9);
    expect(dots[0].opacity).toBeGreaterThan(dots[dots.length - 1].opacity);
  });
});
