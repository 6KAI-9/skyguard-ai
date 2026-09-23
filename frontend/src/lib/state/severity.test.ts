import { describe, expect, it } from "vitest";
import { countByState, toStationState } from "./severity";

const row = (status: string | null) => ({ id: "x", status }) as never;

describe("toStationState", () => {
  it("maps each backend severity to its state", () => {
    expect(toStationState("NORMAL")).toBe("normal");
    expect(toStationState("WATCH")).toBe("watch");
    expect(toStationState("SUSPICIOUS")).toBe("suspicious");
    expect(toStationState("CRITICAL")).toBe("critical");
  });

  it("keeps null as null, never as normal", () => {
    expect(toStationState(null)).toBeNull();
    expect(toStationState(undefined)).toBeNull();
  });
});

describe("countByState", () => {
  it("counts an unassessed station as unassessed, not as healthy", () => {
    const counts = countByState([row("NORMAL"), row(null), row("CRITICAL")]);
    expect(counts).toEqual({ normal: 1, watch: 0, suspicious: 0, critical: 1, unassessed: 1 });
  });

  it("counts an empty network as all zeros", () => {
    expect(countByState([])).toEqual({ normal: 0, watch: 0, suspicious: 0, critical: 0, unassessed: 0 });
  });
});
