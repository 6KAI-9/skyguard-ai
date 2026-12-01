import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Schemas } from "@/lib/api/client";
import { station, verdict } from "@/lib/testing/fixtures";
import { Inspector, rangeOf } from "./Inspector";

const calcutta = station({ id: "AWS-004", name: "Calcutta / Dum Dum", status: "CRITICAL", health: 98, trust: 61 });

const history = (temps: number[]): Schemas["StationHistory"] => ({
  station_id: "AWS-004",
  start: "2024-02-16T09:00:00Z",
  end: "2024-02-17T09:00:00Z",
  interval_seconds: 3600,
  downsampled_from: temps.length,
  points: temps.map((t, i) => ({
    timestamp: `2024-02-17T0${i}:00:00Z`,
    observed: { temperature: t, pressure: i % 2 ? 1016.1 : 1012.6, humidity: i % 2 ? 91 : 61 },
    expected: { temperature: t, pressure: 1014, humidity: 80 },
    anomaly_score: null,
  })),
});

const spike = verdict({
  station_id: "AWS-004",
  observed: { temperature: 32.2, pressure: 1014.9, humidity: 88 },
  anomaly: { score: 0.94, flagged: true, severity: "CRITICAL" },
  root_cause: { type: "SPIKE", faulty_variable: "temperature", confidence: 0.9 },
  correction: { applied: true, value: 19.6, prediction_interval: [18.9, 20.4] },
});

describe("rangeOf", () => {
  it("takes the low and high of a variable over the history, skipping gaps", () => {
    const h = history([17.8, 27.9, 20]);
    h.points[1].observed.temperature = null;
    expect(rangeOf(h, "temperature")).toEqual({ low: 17.8, high: 20, mean: (17.8 + 20) / 2 });
  });

  it("is empty without history", () => {
    expect(rangeOf(undefined, "temperature")).toEqual({ low: null, high: null, mean: null });
  });
});

describe("Inspector", () => {
  it("names the station, its state and what was flagged", () => {
    render(<Inspector station={calcutta} verdict={spike} history={history([17.8, 27.9])} />);
    const panel = screen.getByRole("region", { name: "Selected station" });
    expect(within(panel).getByText("AWS-004 · Calcutta / Dum Dum")).toBeInTheDocument();
    expect(within(panel).getByText("Critical")).toBeInTheDocument();
    expect(within(panel).getByText("Temperature", { selector: "[data-chip]" })).toBeInTheDocument();
    expect(within(panel).getByText("Spike", { selector: "[data-chip]" })).toBeInTheDocument();
  });

  it("keeps the raw reading beside the correction, and the band it came with", () => {
    render(<Inspector station={calcutta} verdict={spike} history={history([17.8, 27.9])} />);
    expect(screen.getByText("above 24 h range")).toBeInTheDocument();
    const details = screen.getByText("Corrected").closest("[role=tooltip]") as HTMLElement;
    expect(within(details).getByText("32.2 °C")).toBeInTheDocument();
    expect(within(details).getByText("19.6 °C")).toBeInTheDocument();
    expect(within(details).getByText("18.9 – 20.4")).toBeInTheDocument();
  });

  it("draws no corrected row when no correction was applied", () => {
    render(<Inspector station={calcutta} verdict={verdict({ station_id: "AWS-004" })} history={history([17.8, 27.9])} />);
    expect(screen.queryByText("Corrected")).toBeNull();
  });

  it("waits for a reading rather than showing zeros", () => {
    render(<Inspector station={station({ id: "AWS-009", status: null, health: null, trust: null })} verdict={null} history={undefined} />);
    expect(screen.getAllByText("No reading yet")).toHaveLength(3);
    expect(screen.getAllByText("never assessed").length).toBeGreaterThanOrEqual(2);
  });
});
