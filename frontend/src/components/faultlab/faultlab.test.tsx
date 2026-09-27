/**
 * FaultLab's promises: latency is measured to the injected station's first
 * alert, a refused injection says why in the backend's words, and a sealed
 * scenario can be seen but not fired (§1.1).
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { firstAlertAfter } from "@/lib/live/latency";
import { FaultLab } from "./FaultLab";

afterEach(() => vi.unstubAllGlobals());

const alert = (id: string, station_id: string, raised_at: string, severity = "CRITICAL") =>
  ({ id, station_id, raised_at, severity }) as never;
const verdict = (station_id: string, timestamp: string) => ({ station_id, timestamp }) as never;

describe("firstAlertAfter", () => {
  const since = "2024-01-08T10:00:00Z";
  const verdicts = [
    verdict("AWS-001", "2024-01-08T09:00:00Z"),
    verdict("AWS-001", "2024-01-08T10:00:00Z"),
    verdict("AWS-002", "2024-01-08T10:00:00Z"),
    verdict("AWS-001", "2024-01-08T11:00:00Z"),
  ];

  it("finds the injected station's first alert raised at or after the fault began", () => {
    const found = firstAlertAfter(
      [
        alert("ALERT-1", "AWS-001", "2024-01-08T09:00:00Z"),
        alert("ALERT-2", "AWS-002", "2024-01-08T10:00:00Z"),
        alert("ALERT-3", "AWS-001", "2024-01-08T11:00:00Z"),
      ],
      verdicts,
      "AWS-001",
      since,
    );
    expect(found?.alert.id).toBe("ALERT-3");
    // AWS-001's readings from 10:00: 10:00 is reading 0, 11:00 is reading 1.
    expect(found?.readingIndex).toBe(1);
  });

  it("counts an alert whatever severity label it carries", () => {
    // The live stack raised alerts labelled NORMAL (ADR-0080); an alert is still
    // the system saying something is wrong, so latency is measured to it.
    const found = firstAlertAfter([alert("ALERT-9", "AWS-001", "2024-01-08T10:00:00Z", "NORMAL")], verdicts, "AWS-001", since);
    expect(found?.alert.id).toBe("ALERT-9");
  });

  it("returns null while no alert has been raised", () => {
    expect(firstAlertAfter([], verdicts, "AWS-001", since)).toBeNull();
  });
});

function stub(injectStatus: number, injectBody: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const reply = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status }));
      if (url.includes("/faultlab/inject") && init?.method === "POST") return reply(injectStatus, injectBody);
      if (url.includes("/faultlab/scenarios"))
        return reply(200, {
          scenarios: [
            { id: "dev-spike", name: "Spike", description: "A single-reading spike.", fault_type: "SPIKE", sealed: false, severity_bands: ["mild", "severe"], variables: ["temperature"] },
            { id: "test-drift", name: "Held-out drift", description: "Sealed.", fault_type: "DRIFT", sealed: true, severity_bands: ["moderate"], variables: ["humidity"] },
          ],
        });
      if (url.includes("/stations"))
        return reply(200, {
          stations: [
            { id: "AWS-001", name: "New Delhi / Palam", latitude: 28.6, longitude: 77.1, elevation_m: 220 },
            { id: "AWS-004", name: "Kolkata / Dum Dum", latitude: 22.6, longitude: 88.4, elevation_m: 6 },
          ],
        });
      return reply(200, { alerts: [], total: 0 });
    }),
  );
}

function renderLab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <FaultLab />
    </QueryClientProvider>,
  );
}

describe("FaultLab", () => {
  it("shows the backend's reason when an injection is refused", async () => {
    stub(409, { detail: "the running stream is AWS-001, not AWS-004" });
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: /inject/i }));
    expect(await screen.findByText(/the running stream is AWS-001, not AWS-004/)).toBeInTheDocument();
  });

  it("lists a sealed scenario but will not let it be chosen", async () => {
    stub(202, {});
    renderLab();
    const sealed = await screen.findByRole("button", { name: /held-out drift/i });
    expect(sealed).toBeDisabled();
    expect(sealed).toHaveTextContent(/sealed/i);
  });

  it("offers every station alike, because the whole network streams (ADR-0090)", async () => {
    stub(202, {});
    renderLab();
    const select = await screen.findByLabelText(/station/i);
    await screen.findByRole("option", { name: "AWS-004" });
    const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
    expect(options).toEqual(["AWS-001", "AWS-004"]);
  });

  it("defaults to the narrative station", async () => {
    stub(202, {});
    renderLab();
    expect(await screen.findByLabelText(/station/i)).toHaveValue("AWS-001");
  });
});
