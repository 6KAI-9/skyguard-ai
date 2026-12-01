/**
 * The two cards beside the map. The scatter plots only readings that carry both
 * temperature and dew point, and marks the selected station's newest one; the
 * score card shows a score only from a verdict that arrived.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { verdict } from "@/lib/testing/fixtures";
import { CoherenceScatter } from "./CoherenceScatter";
import { ScoreCard } from "./ScoreCard";

describe("CoherenceScatter", () => {
  const verdicts = [
    verdict({ station_id: "AWS-001", timestamp: "2024-02-17T08:00:00Z" }),
    verdict({ station_id: "AWS-004", timestamp: "2024-02-17T08:00:00Z", observed: { temperature: 24 }, derived: { dew_point: 17 } }),
    verdict({ station_id: "AWS-004", timestamp: "2024-02-17T09:00:00Z", observed: { temperature: 32.2 }, derived: { dew_point: 17.4 } }),
    verdict({ station_id: "AWS-002", derived: { dew_point: null } }),
  ];

  it("plots every reading that has both temperature and dew point", () => {
    const { container } = render(<CoherenceScatter verdicts={verdicts} selected="AWS-004" />);
    expect(container.querySelectorAll("[data-point]")).toHaveLength(3);
  });

  it("marks the selected station's newest reading, not an older one", () => {
    const { container } = render(<CoherenceScatter verdicts={verdicts} selected="AWS-004" />);
    const mark = container.querySelector("[data-highlight]");
    expect(mark).not.toBeNull();
    expect(mark?.getAttribute("data-t")).toBe("32.2");
  });

  it("draws the saturation line a physical reading cannot cross", () => {
    const { container } = render(<CoherenceScatter verdicts={verdicts} selected="AWS-004" />);
    expect(container.querySelector("[data-saturation]")).not.toBeNull();
  });

  it("says it is waiting rather than drawing empty axes", () => {
    render(<CoherenceScatter verdicts={[]} selected="AWS-004" />);
    expect(screen.getByText(/waiting for readings/i)).toBeInTheDocument();
  });
});

describe("ScoreCard", () => {
  it("shows the newest score as a meter", () => {
    render(<ScoreCard stationId="AWS-004" verdict={verdict({ station_id: "AWS-004", anomaly: { score: 0.94, flagged: true } })} />);
    expect(screen.getByText("0.94")).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: /anomaly score/i })).toHaveAttribute("aria-valuenow", "0.94");
  });

  it("waits for the station's first verdict instead of showing zero", () => {
    render(<ScoreCard stationId="AWS-004" verdict={null} />);
    expect(screen.getByText("Waiting for the next reading from AWS-004")).toBeInTheDocument();
    expect(screen.queryByRole("meter")).toBeNull();
  });
});
