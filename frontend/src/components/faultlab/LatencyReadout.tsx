"use client";

/**
 * The live detection latency readout (§15.2 row 5).
 *
 * After an injection is accepted it watches the socket for the injected
 * station's first alert, and reports two latencies: wall-clock time from the
 * acknowledgement to that alert arriving, and which faulted reading raised it.
 * Then it links to the alert. It subscribes to the live store rather than
 * polling, so the moment is the moment the frame landed.
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import type { AlertSummary, Schemas } from "@/lib/api/client";
import { ROOT_CAUSE_LABEL } from "@/lib/format/labels";
import { formatIst } from "@/lib/format/time";
import { firstAlertAfter } from "@/lib/live/latency";
import { useLiveStore } from "@/lib/live/store";

type Hit = { alert: AlertSummary; readingIndex: number; detectedAt: number };

export function LatencyReadout({ ack, ackAt }: { ack: Schemas["FaultInjectionAck"]; ackAt: number }) {
  const [hit, setHit] = useState<Hit | null>(null);

  useEffect(() => {
    const unsubscribe = useLiveStore.subscribe((state) => {
      const found = firstAlertAfter(state.alerts, state.verdicts, ack.station_id, ack.starts_at);
      if (!found) return;
      setHit({ ...found, detectedAt: Date.now() });
      unsubscribe();
    });
    return unsubscribe;
  }, [ack.station_id, ack.starts_at]);

  if (!hit) {
    return (
      <p className="text-sm text-muted" role="status">
        Watching {ack.station_id} for the fault. The faulted readings start at {formatIst(ack.starts_at)} in the
        stream.
      </p>
    );
  }

  const seconds = Math.max(0, (hit.detectedAt - ackAt) / 1000);
  return (
    <div className="grid gap-3" role="status">
      <p className="text-5xl font-semibold tracking-tight text-text" style={{ fontVariantNumeric: "tabular-nums" }}>
        {seconds.toFixed(1)} s
      </p>
      <p className="text-sm text-muted">
        from injection to the alert, raised on faulted reading{" "}
        <span className="text-text">{hit.readingIndex + 1}</span> as{" "}
        {ROOT_CAUSE_LABEL[hit.alert.root_cause].toLowerCase()}.
      </p>
      <Link
        href={`/alerts/${hit.alert.id}`}
        className="w-fit rounded-full border border-accent px-4 py-1.5 text-sm text-text hover:bg-control focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        Investigate {hit.alert.id}
      </Link>
    </div>
  );
}
