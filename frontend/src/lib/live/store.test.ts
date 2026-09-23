import { beforeEach, describe, expect, it } from "vitest";
import { useLiveStore, type LiveFrame } from "./store";

const verdictFrame = (sequence: number): LiveFrame => ({
  kind: "verdict",
  sequence,
  verdict: { station_id: "AWS-001", timestamp: "2024-01-08T01:00:00Z" } as never,
});

describe("useLiveStore", () => {
  beforeEach(() => useLiveStore.getState().reset());

  it("records verdicts in arrival order", () => {
    useLiveStore.getState().ingest(verdictFrame(0));
    useLiveStore.getState().ingest(verdictFrame(1));
    expect(useLiveStore.getState().verdicts).toHaveLength(2);
  });

  it("counts a sequence gap rather than smoothing over it", () => {
    useLiveStore.getState().ingest(verdictFrame(0));
    useLiveStore.getState().ingest(verdictFrame(5));
    expect(useLiveStore.getState().gaps).toBe(1);
    expect(useLiveStore.getState().lastSequence).toBe(5);
  });

  it("does not count a gap on the first frame of a connection", () => {
    useLiveStore.getState().ingest(verdictFrame(37));
    expect(useLiveStore.getState().gaps).toBe(0);
  });

  it("ignores a heartbeat for telemetry but still tracks its sequence", () => {
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    expect(useLiveStore.getState().verdicts).toHaveLength(0);
    expect(useLiveStore.getState().lastSequence).toBe(0);
  });

  it("clears the sequence baseline on reconnect, so the next frame is not a gap", () => {
    useLiveStore.getState().ingest(verdictFrame(900));
    useLiveStore.getState().setConnected(true);
    useLiveStore.getState().ingest(verdictFrame(0));
    expect(useLiveStore.getState().gaps).toBe(0);
  });

  it("hands subscribers a new array per frame, so a selector sees the change", () => {
    useLiveStore.getState().ingest(verdictFrame(0));
    const before = useLiveStore.getState().verdicts;
    useLiveStore.getState().ingest(verdictFrame(1));
    expect(useLiveStore.getState().verdicts).not.toBe(before);
  });
});
