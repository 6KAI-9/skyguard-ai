import { describe, expect, it } from "vitest";
import { createRingBuffer } from "./buffer";

describe("createRingBuffer", () => {
  it("keeps items in arrival order", () => {
    const buffer = createRingBuffer<number>(4);
    [1, 2, 3].forEach((n) => buffer.push(n));
    expect(buffer.items()).toEqual([1, 2, 3]);
  });

  it("drops the oldest once capacity is reached, never the newest", () => {
    const buffer = createRingBuffer<number>(3);
    [1, 2, 3, 4, 5].forEach((n) => buffer.push(n));
    expect(buffer.items()).toEqual([3, 4, 5]);
    expect(buffer.size()).toBe(3);
  });

  it("refuses a capacity below one rather than silently holding nothing", () => {
    expect(() => createRingBuffer<number>(0)).toThrow(/capacity/i);
  });

  it("empties on clear, so a reconnect does not inherit the last connection", () => {
    const buffer = createRingBuffer<number>(3);
    [1, 2].forEach((n) => buffer.push(n));
    buffer.clear();
    expect(buffer.size()).toBe(0);
    expect(buffer.items()).toEqual([]);
  });
});
