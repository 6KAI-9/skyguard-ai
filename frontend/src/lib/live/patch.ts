/**
 * A frame from the socket updates the same cache a fetch filled.
 *
 * Patching rather than invalidating: an invalidate would refetch the whole
 * list on every scored reading, which at the simulator's pace is a request per
 * tick. The cache is only touched if something has already populated it -
 * writing into an empty cache would leave a partial list that looks complete.
 *
 * Only alerts are patched. A station row's status, health and trust are
 * computed by the backend across many verdicts; re-deriving them here from one
 * verdict would be a second implementation of that logic, free to disagree
 * with the first (ADR-0074).
 */
import type { QueryClient } from "@tanstack/react-query";
import { alertsQueryKey, type AlertList } from "@/lib/api/queries";
import type { LiveFrame } from "./store";

export function applyFrame(client: QueryClient, frame: LiveFrame): void {
  if (frame.kind !== "alert" || !frame.alert) return;

  const current = client.getQueryData<AlertList>(alertsQueryKey);
  if (!current) return;

  const incoming = frame.alert;
  const existing = current.alerts.findIndex((row) => row.id === incoming.id);

  if (existing >= 0) {
    // An alert that closed arrives as the same id with closed_at set. Replacing
    // in place keeps its position; prepending would make a closure look like a
    // new alert, which is the opposite of what it is.
    const alerts = [...current.alerts];
    alerts[existing] = incoming;
    client.setQueryData<AlertList>(alertsQueryKey, { ...current, alerts });
    return;
  }

  client.setQueryData<AlertList>(alertsQueryKey, {
    alerts: [incoming, ...current.alerts],
    total: current.total + 1,
  });
}
