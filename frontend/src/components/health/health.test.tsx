/**
 * Sensor Health's promises: risk sorts the table, a missing drift estimate is
 * never a slope of zero, and time to threshold is never a date (§20.1).
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { buildRows, MaintenanceTable } from "./MaintenanceTable";

const health = (station_id: string, current: Record<string, unknown>, recommendation: string | null = null) =>
  ({ station_id, current, series: [], maintenance_recommendation: recommendation }) as never;

const variable = (risk: string, drift: unknown, value = 80) => ({ health: value, degradation_risk: risk, drift });

describe("buildRows", () => {
  it("puts HIGH risk first and never-assessed stations last", () => {
    const rows = buildRows([
      health("AWS-002", {}),
      health("AWS-001", { temperature: variable("LOW", null), humidity: variable("HIGH", null, 41) }),
    ]);
    expect(rows[0]).toMatchObject({ stationId: "AWS-001", variable: "humidity" });
    expect(rows[rows.length - 1]).toMatchObject({ stationId: "AWS-002", variable: null });
  });
});

describe("MaintenanceTable", () => {
  it("says not enough history when there is no drift estimate", () => {
    render(<MaintenanceTable healths={[health("AWS-001", { pressure: variable("LOW", null) })]} />);
    const row = screen.getByRole("row", { name: /AWS-001/ });
    expect(within(row).getByText(/not enough history/i)).toBeInTheDocument();
    expect(within(row).queryByText(/^0(\.0+)?\b/)).not.toBeInTheDocument();
  });

  it("labels time to threshold as linear continuation and prints no date", () => {
    render(
      <MaintenanceTable
        healths={[
          health("AWS-001", {
            humidity: variable("HIGH", { slope_per_day: -1.8, confidence_interval: [-2.4, -1.1], time_to_threshold_hours: 70 }),
          }),
        ]}
      />,
    );
    const row = screen.getByRole("row", { name: /AWS-001/ });
    expect(within(row).getByText(/under linear continuation/i)).toBeInTheDocument();
    expect(row.textContent).not.toMatch(/\b(19|20)\d{2}\b|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec/);
    expect(within(row).getByText(/-2\.4.*-1\.1/)).toBeInTheDocument();
  });

  it("renders an unassessed station as never assessed", () => {
    render(<MaintenanceTable healths={[health("AWS-006", {})]} />);
    expect(within(screen.getByRole("row", { name: /AWS-006/ })).getByText(/never assessed/i)).toBeInTheDocument();
  });

  it("carries each station's maintenance recommendation", () => {
    render(
      <MaintenanceTable
        healths={[health("AWS-001", { humidity: variable("HIGH", null) }, "Inspect and recalibrate the hygrometer.")]}
      />,
    );
    expect(screen.getByText("Inspect and recalibrate the hygrometer.")).toBeInTheDocument();
  });
});
