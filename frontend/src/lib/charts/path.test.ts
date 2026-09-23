import { describe, expect, it } from "vitest";
import { domainOf, linePath } from "./path";

const x = (t: number) => t;
const y = (v: number) => v;

describe("linePath", () => {
  it("joins consecutive readings into one line", () => {
    expect(linePath([{ t: 0, v: 1 }, { t: 1, v: 2 }, { t: 2, v: 3 }], x, y)).toBe("M0,1L1,2L2,3");
  });

  it("breaks the line at a missing reading instead of drawing it at zero", () => {
    const d = linePath([{ t: 0, v: 5 }, { t: 1, v: null }, { t: 2, v: 7 }], x, y);
    expect(d).toBe("M0,5M2,7");
    expect(d).not.toContain(",0");
  });

  it("draws nothing for a series with no readings", () => {
    expect(linePath([{ t: 0, v: null }, { t: 1, v: null }], x, y)).toBe("");
  });

  it("gives a lone reading a visible mark rather than an empty move", () => {
    expect(linePath([{ t: 3, v: 4 }], x, y)).toBe("M3,4h0.01");
  });
});

describe("domainOf", () => {
  it("spans the readings, ignoring nulls, with headroom", () => {
    const [lo, hi] = domainOf([10, null, 20])!;
    expect(lo).toBeLessThan(10);
    expect(hi).toBeGreaterThan(20);
  });

  it("returns null when there is nothing to scale", () => {
    expect(domainOf([null, null])).toBeNull();
  });

  it("widens a flat series so it is drawn mid-height, not on an edge", () => {
    const [lo, hi] = domainOf([5, 5])!;
    expect(lo).toBeLessThan(5);
    expect(hi).toBeGreaterThan(5);
  });
});
