import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Sparkline, TimeSeries } from "./TimeSeries";

const t0 = Date.parse("2024-01-08T00:00:00Z");
const pts = (vs: (number | null)[]) => vs.map((v, i) => ({ t: t0 + i * 3_600_000, v }));

describe("TimeSeries", () => {
  it("names each series in a legend", () => {
    render(
      <TimeSeries
        title="Temperature"
        series={[
          { label: "Observed", points: pts([20, 21, 22]), ink: "var(--sg-text)" },
          { label: "Expected", points: pts([20, 20.5, 21]), ink: "var(--sg-muted)", dashed: true },
        ]}
      />,
    );
    expect(screen.getByText("Observed")).toBeInTheDocument();
    expect(screen.getByText("Expected")).toBeInTheDocument();
  });

  it("says there are no readings rather than drawing an empty axis", () => {
    render(<TimeSeries title="Humidity" series={[{ label: "Observed", points: pts([null, null]), ink: "x" }]} />);
    expect(screen.getByText(/no readings yet/i)).toBeInTheDocument();
  });

  it("labels its time axis in IST", () => {
    render(<TimeSeries title="Pressure" series={[{ label: "Observed", points: pts([1000, 1001, 1002]), ink: "x" }]} />);
    expect(screen.getAllByText(/^\d{2}:\d{2}$/).length).toBeGreaterThan(0);
    expect(screen.getByText(/IST/)).toBeInTheDocument();
  });
});

describe("Sparkline", () => {
  it("draws nothing, and says so, for an empty series", () => {
    render(<Sparkline points={[]} label="Temperature trend" />);
    expect(screen.getByRole("img", { name: /temperature trend.*no readings/i })).toBeInTheDocument();
  });
});
