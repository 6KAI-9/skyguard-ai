import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { alert, verdict } from "@/lib/testing/fixtures";
import { EvidenceRadar } from "./EvidenceRadar";
import { FlaggedHours, flaggedHours } from "./FlaggedHours";

describe("EvidenceRadar", () => {
  it("draws the five core channels, each labelled with its score", () => {
    render(<EvidenceRadar verdict={verdict({ anomaly: { evidence: { statistical: 0.97 } } })} />);
    expect(screen.getAllByTestId("radar-axis")).toHaveLength(5);
    expect(screen.getByText("Statistical 0.97")).toBeInTheDocument();
    expect(screen.queryByText(/ERA5/)).toBeNull();
  });

  it("adds ERA5 only when it took part in the verdict", () => {
    const v = verdict({
      anomaly: { evidence: { reanalysis: 0.4 } },
      explanation: { narrative: "", contributions: [{ channel: "reanalysis", weight: 0.1 }, { channel: "statistical", weight: 0.9 }] },
    });
    render(<EvidenceRadar verdict={v} />);
    expect(screen.getAllByTestId("radar-axis")).toHaveLength(6);
  });

  it("waits for a verdict", () => {
    render(<EvidenceRadar verdict={null} />);
    expect(screen.getByText(/waiting for the next reading/i)).toBeInTheDocument();
  });
});

describe("flaggedHours", () => {
  const until = "2024-02-17T09:00:00Z";

  it("counts distinct clock hours with an alert in the 30 days up to the last report", () => {
    const alerts = [
      alert({ raised_at: "2024-02-17T08:10:00Z" }),
      alert({ raised_at: "2024-02-17T08:40:00Z" }),
      alert({ raised_at: "2024-02-01T00:05:00Z" }),
      alert({ raised_at: "2023-12-01T00:00:00Z" }),
    ];
    expect(flaggedHours(alerts, until).hours).toBe(2);
  });

  it("marks the block each alert fell in, and no other", () => {
    const { blocks } = flaggedHours([alert({ raised_at: "2024-02-17T08:10:00Z" })], until);
    expect(blocks).toHaveLength(180);
    expect(blocks.filter(Boolean)).toHaveLength(1);
  });
});

describe("FlaggedHours", () => {
  it("says 'at least' when the alert list was cut short by paging", () => {
    render(<FlaggedHours alerts={[alert()]} total={500} until="2024-02-17T09:00:00Z" />);
    expect(screen.getByText("at least 1 flagged hour")).toBeInTheDocument();
  });

  it("says there is no report yet rather than claiming a quiet month", () => {
    render(<FlaggedHours alerts={[]} total={0} until={null} />);
    expect(screen.getByText("No reports yet")).toBeInTheDocument();
  });
});
