/**
 * The Command Centre's tiles. What is asserted is what an operator would be
 * misled by if it broke: a never-assessed station shown as a number, counts that
 * fold unknown into healthy, an empty alert box that could mean "not loaded",
 * and a dropped frame that goes unmentioned.
 */
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { useLiveStore } from "@/lib/live/store";
import { AlertStream, AlertTally } from "./AlertStream";
import { CountTiles } from "./CountTiles";
import { LiveStatus } from "./LiveStatus";
import { StationGrid } from "./StationGrid";

const station = (over: Record<string, unknown>) =>
  ({
    id: "AWS-001",
    name: "New Delhi / Palam",
    latitude: 28.6,
    longitude: 77.1,
    elevation_m: 220,
    status: "NORMAL",
    health: 97,
    trust: 88,
    last_reported_at: "2024-01-08T08:35:00Z",
    ...over,
  }) as never;

const alert = (over: Record<string, unknown>) =>
  ({
    id: "ALERT-0001",
    station_id: "AWS-001",
    severity: "CRITICAL",
    root_cause: "SPIKE",
    faulty_variable: "temperature",
    raised_at: "2024-01-08T08:35:00Z",
    closed_at: null,
    anomaly_score: 0.98,
    acknowledged: false,
    ...over,
  }) as never;

describe("StationGrid", () => {
  it("renders an unassessed station as never assessed, never as a number", () => {
    render(
      <StationGrid
        stations={[
          station({ id: "AWS-003", status: null, health: null, trust: null, last_reported_at: null }),
        ]}
      />,
    );
    const row = screen.getByRole("row", { name: /AWS-003/ });
    expect(within(row).getAllByText(/never assessed/i).length).toBeGreaterThanOrEqual(3);
    expect(within(row).getByText(/never reported/i)).toBeInTheDocument();
    expect(within(row).queryByText("0")).not.toBeInTheDocument();
  });

  it("shows an assessed station's figures and its last report in IST", () => {
    render(<StationGrid stations={[station({})]} />);
    const row = screen.getByRole("row", { name: /AWS-001/ });
    expect(within(row).getByText("97")).toBeInTheDocument();
    expect(within(row).getByText("88")).toBeInTheDocument();
    expect(within(row).getByText(/14:05 IST/)).toBeInTheDocument();
  });

  it("gives each assessed figure a 0-100 meter, so 73 against 98 reads at a distance", () => {
    render(<StationGrid stations={[station({ health: 73, trust: 90 })]} />);
    const row = screen.getByRole("row", { name: /AWS-001/ });
    const meters = within(row).getAllByRole("meter");
    expect(meters.map((m) => m.getAttribute("aria-valuenow"))).toEqual(["73", "90"]);
    expect(meters[0]).toHaveAttribute("aria-valuemin", "0");
    expect(meters[0]).toHaveAttribute("aria-valuemax", "100");
  });

  it("draws no meter for a station nothing has assessed - an empty bar would read as zero", () => {
    render(<StationGrid stations={[station({ status: null, health: null, trust: null })]} />);
    expect(screen.queryByRole("meter")).not.toBeInTheDocument();
  });

  it("links each station to its page", () => {
    render(<StationGrid stations={[station({})]} />);
    expect(screen.getByRole("link", { name: "AWS-001" })).toHaveAttribute("href", "/stations/AWS-001");
  });
});

describe("CountTiles", () => {
  it("counts by state and keeps unassessed separate from healthy", () => {
    render(
      <CountTiles
        stations={[station({ status: "NORMAL" }), station({ status: null }), station({ status: "CRITICAL" })]}
      />,
    );
    expect(screen.getByRole("group", { name: /^normal/i })).toHaveTextContent("1");
    expect(screen.getByRole("group", { name: /never assessed/i })).toHaveTextContent("1");
    expect(screen.getByRole("group", { name: /critical/i })).toHaveTextContent("1");
    expect(screen.getByRole("group", { name: /watch/i })).toHaveTextContent("0");
  });
});

describe("AlertStream", () => {
  it("says so when there are no alerts, rather than rendering an empty box", () => {
    render(<AlertStream alerts={[]} />);
    expect(screen.getByText(/no active alerts/i)).toBeInTheDocument();
  });

  it("shows the raised time in IST, the root cause and the faulty variable", () => {
    render(<AlertStream alerts={[alert({})]} />);
    expect(screen.getByText(/14:05 IST/)).toBeInTheDocument();
    expect(screen.getByText(/spike/i)).toBeInTheDocument();
    expect(screen.getByText(/temperature/i)).toBeInTheDocument();
  });

  it("says nothing is active when every alert has closed, and still lists the closed ones", () => {
    render(
      <AlertStream
        alerts={[
          alert({ id: "ALERT-0002", closed_at: "2024-01-08T09:00:00Z" }),
          alert({ id: "ALERT-0001", closed_at: "2024-01-08T08:50:00Z" }),
        ]}
      />,
    );
    expect(screen.getByText(/no active alerts/i)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /AWS-001/ })).toHaveLength(2);
  });

  it("does not claim nothing is active while an alert is open", () => {
    render(<AlertStream alerts={[alert({}), alert({ id: "ALERT-0002", closed_at: "2024-01-08T09:00:00Z" })]} />);
    expect(screen.queryByText(/no active alerts/i)).not.toBeInTheDocument();
  });

  it("tallies active against closed for the panel header", () => {
    render(
      <AlertTally
        alerts={[alert({}), alert({ id: "B", closed_at: "2024-01-08T09:00:00Z" }), alert({ id: "C", closed_at: "2024-01-08T09:10:00Z" })]}
      />,
    );
    expect(screen.getByText("1 active, 2 closed")).toBeInTheDocument();
  });

  it("marks a closed alert as closed", () => {
    render(<AlertStream alerts={[alert({ closed_at: "2024-01-08T09:00:00Z" })]} />);
    expect(screen.getByText(/closed/i)).toBeInTheDocument();
  });

  it("links each alert to its investigation page", () => {
    render(<AlertStream alerts={[alert({})]} />);
    expect(screen.getByRole("link", { name: /AWS-001/ })).toHaveAttribute("href", "/alerts/ALERT-0001");
  });
});

describe("LiveStatus", () => {
  beforeEach(() => useLiveStore.getState().reset());

  it("says reconnecting before the socket opens", () => {
    render(<LiveStatus />);
    expect(screen.getByText(/reconnecting/i)).toBeInTheDocument();
  });

  it("says live once connected, with no gap marker on a clean stream", () => {
    useLiveStore.getState().setConnected(true);
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 1 });
    render(<LiveStatus />);
    expect(screen.getByText(/^live$/i)).toBeInTheDocument();
    expect(screen.queryByText(/stream gap/i)).not.toBeInTheDocument();
  });

  it("shows a stream gap instead of smoothing it over", () => {
    useLiveStore.getState().setConnected(true);
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 4 });
    render(<LiveStatus />);
    expect(screen.getByText(/stream gap/i)).toBeInTheDocument();
  });
});
