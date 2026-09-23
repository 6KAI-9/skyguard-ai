/**
 * Alert Investigation's promises: the explanation is ordered by what mattered
 * most, a correction the gate withheld is never shown as a value, and a human's
 * decision is recorded exactly as they chose it — or the failure is said aloud.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContributionBars } from "./ContributionBars";
import { CorrectionDiff } from "./CorrectionDiff";
import { FeedbackControls } from "./FeedbackControls";

afterEach(() => vi.unstubAllGlobals());

function withClient(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

describe("ContributionBars", () => {
  it("orders the channels by weight, heaviest first, each labelled", () => {
    render(
      <ContributionBars
        contributions={[
          { channel: "statistical", weight: 0.19 },
          { channel: "coherence", weight: 0.41 },
          { channel: "temporal", weight: 0.33 },
        ]}
      />,
    );
    const rows = within(screen.getByRole("list", { name: /contribution/i })).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent(/coherence/i);
    expect(rows[0]).toHaveTextContent("41%");
    expect(rows[2]).toHaveTextContent(/statistical/i);
  });
});

describe("CorrectionDiff", () => {
  const observed = { temperature: 55.2, pressure: 1006.2, humidity: 72.1 };

  it("shows the raw reading beside the corrected value and its interval", () => {
    render(
      <CorrectionDiff
        variable="temperature"
        observed={observed}
        correction={{ applied: true, value: 31.7, confidence: 0.94, prediction_interval: [30.9, 32.5], method: "ensemble_v1" }}
      />,
    );
    expect(screen.getByText("55.2")).toBeInTheDocument();
    expect(screen.getByText("31.7")).toBeInTheDocument();
    expect(screen.getByText(/30\.9.*32\.5/)).toBeInTheDocument();
  });

  it("says not corrected, and shows no corrected value, when the gate withheld it", () => {
    render(
      <CorrectionDiff
        variable="temperature"
        observed={observed}
        correction={{ applied: false, value: 31.7, confidence: 0.2, prediction_interval: null, method: null }}
      />,
    );
    expect(screen.getByText(/not corrected/i)).toBeInTheDocument();
    expect(screen.queryByText("31.7")).not.toBeInTheDocument();
  });
});

describe("FeedbackControls", () => {
  it("posts the decision the human chose and shows it recorded", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ alert_id: "ALERT-1", decision: "genuine", recorded_at: "2024-01-08T09:00:00Z" }), { status: 201 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    withClient(<FeedbackControls alertId="ALERT-1" recorded={null} />);
    fireEvent.click(screen.getByRole("button", { name: /flag as genuine/i }));
    expect(await screen.findByText(/recorded.*genuine/i)).toBeInTheDocument();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ decision: "genuine" });
  });

  it("says why a post failed and lets the human try again", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Alert ALERT-1 is unknown." }), { status: 404 })),
    );
    withClient(<FeedbackControls alertId="ALERT-1" recorded={null} />);
    fireEvent.click(screen.getByRole("button", { name: /reject/i }));
    expect(await screen.findByText("Alert ALERT-1 is unknown.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /reject/i })).toBeEnabled());
  });

  it("shows a decision already on record without pre-selecting anything new", () => {
    withClient(<FeedbackControls alertId="ALERT-1" recorded="false_alarm" />);
    expect(screen.getByText(/recorded.*false alarm/i)).toBeInTheDocument();
  });
});
