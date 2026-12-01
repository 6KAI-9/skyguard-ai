import { beforeEach, describe, expect, it } from "vitest";
import { verdict } from "@/lib/testing/fixtures";
import { latestVerdict, useLiveStore, type LiveFrame } from "./store";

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

describe("latestVerdict", () => {
  it("returns the newest verdict for the station by timestamp, not arrival", () => {
    const newer = verdict({ station_id: "AWS-004", timestamp: "2024-02-17T10:00:00Z" });
    const older = verdict({ station_id: "AWS-004", timestamp: "2024-02-17T09:00:00Z" });
    const other = verdict({ station_id: "AWS-001", timestamp: "2024-02-17T11:00:00Z" });
    expect(latestVerdict([newer, older, other], "AWS-004")).toBe(newer);
  });

  it("is null for a station the stream has not reached yet", () => {
    expect(latestVerdict([verdict({ station_id: "AWS-001" })], "AWS-004")).toBeNull();
  });
});

describe("lastFrameAt", () => {
  beforeEach(() => useLiveStore.getState().reset());

  it("is null before any frame and set when one arrives", () => {
    expect(useLiveStore.getState().lastFrameAt).toBeNull();
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    expect(useLiveStore.getState().lastFrameAt).not.toBeNull();
  });
});
