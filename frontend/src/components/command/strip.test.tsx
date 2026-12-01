import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { alert, verdict } from "@/lib/testing/fixtures";
import { RecentAlerts } from "./RecentAlerts";
import { VerdictStrip } from "./VerdictStrip";

describe("VerdictStrip", () => {
  it("shows the six stages of the newest verdict, each with its outcome", () => {
    render(<VerdictStrip stationId="AWS-001" verdict={verdict()} />);
    const strip = screen.getByRole("region", { name: "Latest verdict" });
    for (const label of ["QC", "Channels", "Fusion", "Guard", "Cause", "Fix"]) {
      expect(within(strip).getByText(label)).toBeInTheDocument();
    }
    expect(within(strip).getByText("Score 0.12")).toBeInTheDocument();
    expect(strip.querySelectorAll("[data-status]")).toHaveLength(6);
  });

  it("waits rather than drawing an empty pipeline", () => {
    render(<VerdictStrip stationId="AWS-004" verdict={null} />);
    expect(screen.getByText("Waiting for the next reading from AWS-004")).toBeInTheDocument();
  });
});

describe("RecentAlerts", () => {
  it("lists the newest alerts first, each linking to its investigation", () => {
    const alerts = [
      alert({ id: "ALERT-0001", raised_at: "2024-02-17T07:00:00Z", root_cause: "DRIFT", station_id: "AWS-002", faulty_variable: "pressure" }),
      alert({ id: "ALERT-0002", raised_at: "2024-02-17T09:00:00Z" }),
    ];
    render(<RecentAlerts alerts={alerts} />);
    const links = screen.getAllByRole("link");
    expect(links[0]).toHaveAttribute("href", "/alerts/ALERT-0002");
    expect(links[0]).toHaveTextContent("Spike on AWS-004 temperature");
    expect(links[1]).toHaveTextContent("Drift on AWS-002 pressure");
  });

  it("names a decision the duty meteorologist took", () => {
    render(<RecentAlerts alerts={[alert({ human_decision: "genuine", acknowledged: true })]} />);
    expect(screen.getByRole("link")).toHaveTextContent(/genuine weather/i);
  });

  it("says so when no alert has been raised", () => {
    render(<RecentAlerts alerts={[]} />);
    expect(screen.getByText("No alerts raised")).toBeInTheDocument();
  });
});
