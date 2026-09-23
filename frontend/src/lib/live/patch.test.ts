import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { applyFrame } from "./patch";
import { alertsQueryKey, stationsQueryKey } from "@/lib/api/queries";

const alert = (id: string) => ({ id, station_id: "AWS-001" }) as never;

describe("applyFrame", () => {
  it("prepends a new alert so the newest is first", () => {
    const client = new QueryClient();
    client.setQueryData(alertsQueryKey, { alerts: [alert("ALERT-0001")], total: 1 });

    applyFrame(client, { kind: "alert", sequence: 1, alert: alert("ALERT-0002") });

    const data = client.getQueryData(alertsQueryKey) as { alerts: { id: string }[]; total: number };
    expect(data.alerts[0].id).toBe("ALERT-0002");
    expect(data.total).toBe(2);
  });

  it("replaces an alert already in the cache rather than duplicating it", () => {
    const client = new QueryClient();
    client.setQueryData(alertsQueryKey, { alerts: [alert("ALERT-0001")], total: 1 });

    applyFrame(client, { kind: "alert", sequence: 2, alert: alert("ALERT-0001") });

    const data = client.getQueryData(alertsQueryKey) as { alerts: { id: string }[]; total: number };
    expect(data.alerts).toHaveLength(1);
    expect(data.total).toBe(1);
  });

  it("leaves the cache untouched when nothing has been fetched yet", () => {
    const client = new QueryClient();
    applyFrame(client, { kind: "alert", sequence: 1, alert: alert("ALERT-0002") });
    expect(client.getQueryData(alertsQueryKey)).toBeUndefined();
  });

  it("does nothing on a heartbeat", () => {
    const client = new QueryClient();
    client.setQueryData(stationsQueryKey, { stations: [] });
    applyFrame(client, { kind: "heartbeat", sequence: 3 });
    expect(client.getQueryData(stationsQueryKey)).toEqual({ stations: [] });
  });
});
