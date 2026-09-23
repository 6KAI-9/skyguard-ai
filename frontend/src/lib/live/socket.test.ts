/**
 * The reconnect policy, driven through a fake WebSocket and fake timers.
 *
 * The socket is the one piece of the spine that talks to the outside world,
 * so what is asserted is its behaviour at the edges: a frame arrives parsed, a
 * bad frame does not kill a good connection, a dead backend is retried with
 * backoff rather than hammered, and teardown actually stops the retrying.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connectLive } from "./socket";

class FakeSocket {
  static instances: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.onclose?.();
  }
}

const latest = () => FakeSocket.instances[FakeSocket.instances.length - 1];

describe("connectLive", () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("parses each message into a frame", () => {
    const onFrame = vi.fn();
    connectLive("ws://x/live", onFrame, () => {}, () => {});
    latest().onmessage?.({ data: '{"kind":"heartbeat","sequence":3}' });
    expect(onFrame).toHaveBeenCalledWith({ kind: "heartbeat", sequence: 3 });
  });

  it("drops a malformed frame without closing a working connection", () => {
    const onFrame = vi.fn();
    connectLive("ws://x/live", onFrame, () => {}, () => {});
    latest().onmessage?.({ data: "not json" });
    expect(onFrame).not.toHaveBeenCalled();
    expect(latest().closed).toBe(false);
  });

  it("reconnects after a close, waiting longer each time", () => {
    connectLive("ws://x/live", () => {}, () => {}, () => {});
    latest().close();
    vi.advanceTimersByTime(499);
    expect(FakeSocket.instances).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.instances).toHaveLength(2);

    latest().close();
    vi.advanceTimersByTime(999);
    expect(FakeSocket.instances).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("resets the backoff once a connection opens", () => {
    connectLive("ws://x/live", () => {}, () => {}, () => {});
    latest().close();
    vi.advanceTimersByTime(500);
    latest().onopen?.();
    latest().close();
    vi.advanceTimersByTime(500);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("stops reconnecting once torn down", () => {
    const stop = connectLive("ws://x/live", () => {}, () => {}, () => {});
    stop();
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.instances).toHaveLength(1);
  });
});
