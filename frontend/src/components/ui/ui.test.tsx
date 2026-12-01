import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const motion = vi.hoisted(() => ({ reduced: false }));
vi.mock("motion/react", () => ({ useReducedMotion: () => motion.reduced }));

import { RangeMeter } from "./RangeMeter";
import { RingGauge, SWEEP_MS } from "./RingGauge";

describe("RingGauge", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    motion.reduced = false;
  });
  afterEach(() => vi.useRealTimers());

  it("states the value to assistive tech at once, and shows the figure only once the ring has swept", () => {
    render(<RingGauge label="Health" value={73} />);
    expect(screen.getByRole("meter", { name: "Health" })).toHaveAttribute("aria-valuenow", "73");
    expect(screen.queryByText("73")).toBeNull();
    act(() => vi.advanceTimersByTime(SWEEP_MS / 2));
    expect(screen.queryByText(/^\d+%?$/)).toBeNull();
    act(() => vi.advanceTimersByTime(SWEEP_MS / 2));
    expect(screen.getByText("73")).toBeInTheDocument();
  });

  it("shows the figure on first paint under reduced motion", () => {
    motion.reduced = true;
    render(<RingGauge label="Trust" value={61} suffix="%" />);
    expect(screen.getByText("61%")).toBeInTheDocument();
  });

  it("draws nothing for a station never assessed", () => {
    render(<RingGauge label="Health" value={null} />);
    expect(screen.getByText("never assessed")).toBeInTheDocument();
    expect(screen.queryByRole("meter")).toBeNull();
  });
});

describe("RangeMeter", () => {
  const base = { label: "Pressure", unit: "hPa", digits: 1 } as const;

  it("places the reading inside its 24-hour range", () => {
    render(<RangeMeter {...base} value={1014} low={1012} high={1016} />);
    expect(screen.getByTestId("range-marker").style.left).toBe("50%");
    expect(screen.getByText("24 h range")).toBeInTheDocument();
  });

  it("pins a reading above the range to the end and says it is above", () => {
    render(<RangeMeter {...base} value={1020} low={1012} high={1016} />);
    expect(screen.getByTestId("range-marker").style.left).toBe("100%");
    expect(screen.getByText("above 24 h range")).toBeInTheDocument();
  });

  it("centres the marker when the range is flat", () => {
    render(<RangeMeter {...base} value={1014} low={1014} high={1014} />);
    expect(screen.getByTestId("range-marker").style.left).toBe("50%");
  });

  it("draws no marker without a reading", () => {
    render(<RangeMeter {...base} value={null} low={1012} high={1016} />);
    expect(screen.queryByTestId("range-marker")).toBeNull();
    expect(screen.getByText("No reading yet")).toBeInTheDocument();
  });

  it("says when there is no history to range against", () => {
    render(<RangeMeter {...base} value={1014} low={null} high={null} />);
    expect(screen.getByText("No 24 h history yet")).toBeInTheDocument();
    expect(screen.queryByTestId("range-marker")).toBeNull();
  });
});
