import { describe, expect, it } from "vitest";
import { formatIst } from "./time";

describe("formatIst", () => {
  it("shows a UTC instant in IST, five and a half hours ahead", () => {
    expect(formatIst("2024-01-08T08:35:00Z")).toBe("08 Jan, 14:05 IST");
  });

  it("crosses midnight correctly", () => {
    expect(formatIst("2024-01-08T20:00:00Z")).toBe("09 Jan, 01:30 IST");
  });

  it("keeps every month to three letters, including en-GB's 'Sept'", () => {
    expect(formatIst("2026-09-24T05:00:00Z")).toBe("24 Sep, 10:30 IST");
  });

  it("passes null through rather than inventing a time", () => {
    expect(formatIst(null)).toBeNull();
    expect(formatIst(undefined)).toBeNull();
  });

  it("refuses to render an unparseable timestamp as a date", () => {
    expect(formatIst("not a time")).toBeNull();
  });
});
