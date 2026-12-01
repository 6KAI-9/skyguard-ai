/**
 * The newest alerts across the network, each a link to its investigation.
 * An empty list says no alert has been raised — never a blank box that could
 * also mean "not loaded" (the caller renders the loading and failure states).
 */
import Link from "next/link";
import type { AlertSummary } from "@/lib/api/client";
import { DECISION_LABEL, ROOT_CAUSE_LABEL, VARIABLE_LABEL } from "@/lib/format/labels";
import { formatIstClock } from "@/lib/format/time";

const SHOWN = 3;

function status(a: AlertSummary): string {
  if (a.human_decision) return DECISION_LABEL[a.human_decision].replace(/^./, (c) => c.toUpperCase());
  return a.acknowledged ? "Acknowledged" : "Open";
}

export function RecentAlerts({ alerts }: { alerts: readonly AlertSummary[] }) {
  if (alerts.length === 0) return <p className="px-6 py-4 text-sm text-muted">No alerts raised</p>;
  const newest = [...alerts].sort((a, b) => b.raised_at.localeCompare(a.raised_at)).slice(0, SHOWN);
  return (
    <ul className="divide-y divide-rule">
      {newest.map((a) => {
        const variable = a.faulty_variable ? ` ${VARIABLE_LABEL[a.faulty_variable].toLowerCase()}` : "";
        return (
          <li key={a.id}>
            <Link
              href={`/alerts/${encodeURIComponent(a.id)}`}
              className="grid grid-cols-[2rem_1fr_7rem_10rem_1rem] items-center gap-4 px-6 py-3 text-[15px] hover:bg-surface"
            >
              <span aria-hidden="true" className="grid h-8 w-8 place-items-center rounded-full bg-surface text-muted">
                !
              </span>
              <span className="text-text">
                {ROOT_CAUSE_LABEL[a.root_cause]} on {a.station_id}
                {variable}
              </span>
              <span className="text-sm text-muted">{formatIstClock(a.raised_at)} IST</span>
              <span className="text-sm text-muted">{status(a)}</span>
              <span aria-hidden="true" className="text-muted">›</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
