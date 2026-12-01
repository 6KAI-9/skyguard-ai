import { describe, expect, it } from "vitest";
import { station } from "@/lib/testing/fixtures";
import { networkSummary } from "./situation";

const NOW = 1_700_000_000_000;
const net = [
  ...Array.from({ length: 8 }, (_, i) => station({ id: `AWS-00${i + 1}`, status: "NORMAL" })),
  station({ id: "AWS-009", status: "CRITICAL" }),
];

describe("networkSummary", () => {
  it("reads like the design: counts by state, then how fresh the stream is", () => {
    expect(networkSummary(net, true, NOW - 12_000, NOW)).toBe(
      "9 stations · 8 normal, 1 critical · Live, updated 12 seconds ago",
    );
  });

  it("never folds an unassessed station into the normal count", () => {
    const list = [station({ id: "AWS-001", status: "NORMAL" }), station({ id: "AWS-002", status: null })];
    expect(networkSummary(list, true, NOW, NOW)).toBe("2 stations · 1 normal, 1 not yet assessed · Live, updated just now");
  });

  it("lists states from calm to severe, skipping the empty ones", () => {
    const list = [station({ id: "A", status: "CRITICAL" }), station({ id: "B", status: "WATCH" }), station({ id: "C", status: "SUSPICIOUS" })];
    expect(networkSummary(list, true, NOW - 1000, NOW)).toBe(
      "3 stations · 1 watch, 1 suspicious, 1 critical · Live, updated 1 second ago",
    );
  });

  it("says the stream is reconnecting rather than claiming freshness", () => {
    expect(networkSummary(net, false, NOW - 2000, NOW)).toBe("9 stations · 8 normal, 1 critical · Reconnecting to the stream");
  });

  it("does not invent an update time before the first frame", () => {
    expect(networkSummary(net, true, null, NOW)).toBe("9 stations · 8 normal, 1 critical · Live, waiting for the first reading");
  });

  it("switches to minutes after a minute", () => {
    expect(networkSummary(net, true, NOW - 125_000, NOW)).toMatch(/updated 2 minutes ago$/);
  });
});
