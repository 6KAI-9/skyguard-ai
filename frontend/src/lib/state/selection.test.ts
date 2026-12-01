import { beforeEach, describe, expect, it } from "vitest";
import { station } from "@/lib/testing/fixtures";
import { NARRATIVE_STATION } from "@/lib/demo";
import { defaultStation, resolveSelection, useSelection } from "./selection";

describe("defaultStation", () => {
  it("opens on the most severe station", () => {
    const list = [
      station({ id: "AWS-001", status: "NORMAL" }),
      station({ id: "AWS-004", status: "CRITICAL" }),
      station({ id: "AWS-006", status: "WATCH" }),
    ];
    expect(defaultStation(list)).toBe("AWS-004");
  });

  it("breaks a tie between equally severe stations by the lower id", () => {
    const list = [station({ id: "AWS-007", status: "SUSPICIOUS" }), station({ id: "AWS-003", status: "SUSPICIOUS" })];
    expect(defaultStation(list)).toBe("AWS-003");
  });

  it("falls back to the narrative station when nothing is above normal", () => {
    const list = [station({ id: "AWS-002", status: "NORMAL" }), station({ id: "AWS-005", status: null })];
    expect(defaultStation(list)).toBe(NARRATIVE_STATION);
  });

  it("never picks an unassessed station as the most severe", () => {
    expect(defaultStation([station({ id: "AWS-009", status: null })])).toBe(NARRATIVE_STATION);
  });
});

describe("useSelection", () => {
  beforeEach(() => useSelection.setState({ stationId: null }));

  it("holds no choice until the operator makes one", () => {
    expect(useSelection.getState().stationId).toBeNull();
  });

  it("keeps the operator's choice over the default", () => {
    useSelection.getState().select("AWS-002");
    const list = [station({ id: "AWS-002" }), station({ id: "AWS-004", status: "CRITICAL" })];
    expect(resolveSelection(useSelection.getState().stationId, list)).toBe("AWS-002");
  });

  it("uses the default when the chosen station is not in the network", () => {
    const list = [station({ id: "AWS-004", status: "CRITICAL" })];
    expect(resolveSelection("AWS-999", list)).toBe("AWS-004");
  });
});
