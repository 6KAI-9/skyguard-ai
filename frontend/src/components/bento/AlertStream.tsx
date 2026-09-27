"use client";

/**
 * The active alert stream, newest first.
 *
 * The socket prepends new alerts into the same cache this reads (ADR-0074), so
 * an alert arrives here without a reload. Each row names the station, what went
 * wrong and in which variable, and when — in IST. A closed alert stays in the
 * stream, muted and marked, because an episode that ended is still evidence.
 * New rows enter with a spring (chrome animates); their values never tween.
 */
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import type { AlertSummary } from "@/lib/api/client";
import { ROOT_CAUSE_LABEL, VARIABLE_LABEL } from "@/lib/format/labels";
import { formatIst } from "@/lib/format/time";
import { toStationState } from "@/lib/state/severity";
import { StateDot } from "@/components/state/Figure";

/** The panel header's count: what needs attention now, against what already ended. */
export function AlertTally({ alerts }: { alerts: readonly AlertSummary[] }) {
  const active = alerts.filter((alert) => !alert.closed_at).length;
  return (
    <span className="text-xs text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
      {active} active, {alerts.length - active} closed
    </span>
  );
}

export function AlertStream({ alerts }: { alerts: readonly AlertSummary[] }) {
  const reducedMotion = useReducedMotion();
  const allClosed = alerts.length > 0 && alerts.every((alert) => alert.closed_at);

  if (alerts.length === 0) {
    return (
      <div className="px-5 pb-5">
        <p className="text-sm text-text">No active alerts.</p>
        <p className="mt-1 text-xs text-muted">
          An alert appears here the moment a reading crosses its station&apos;s operating point.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {allClosed ? (
        // Every episode has ended: say so first, so a muted list is not read as
        // something still happening. The closed rows stay below as evidence.
        <p className="border-t border-rule px-5 py-4 text-sm text-text">
          No active alerts.{" "}
          <span className="text-muted">Every station is inside its operating point; the episodes below have ended.</span>
        </p>
      ) : null}
    <ul className="min-h-0 flex-1 overflow-y-auto border-t border-rule">
      <AnimatePresence initial={false}>
        {alerts.map((alert) => {
          const closed = Boolean(alert.closed_at);
          return (
            <motion.li
              key={alert.id}
              layout={!reducedMotion}
              initial={reducedMotion ? false : { opacity: 0, y: -12 }}
              animate={{ opacity: closed ? 0.55 : 1, y: 0 }}
              transition={{ type: "spring", stiffness: 170, damping: 26 }}
              className="border-b border-rule last:border-b-0"
            >
              <Link
                href={`/alerts/${alert.id}`}
                className="grid grid-cols-[9rem_1fr_auto] items-baseline gap-4 px-5 py-3 hover:bg-canvas focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
              >
                <StateDot state={toStationState(alert.severity)} />
                <span className="min-w-0 truncate text-sm text-text">
                  <span className="font-medium" style={{ fontVariantNumeric: "tabular-nums" }}>
                    {alert.station_id}
                  </span>{" "}
                  <span className="text-muted">
                    {ROOT_CAUSE_LABEL[alert.root_cause]}
                    {alert.faulty_variable ? ` in ${VARIABLE_LABEL[alert.faulty_variable].toLowerCase()}` : ""}
                  </span>
                </span>
                <span className="text-xs text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
                  {closed ? "closed, " : ""}
                  {formatIst(alert.raised_at)}
                </span>
              </Link>
            </motion.li>
          );
        })}
      </AnimatePresence>
    </ul>
    </div>
  );
}
