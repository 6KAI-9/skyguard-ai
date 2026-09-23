"use client";

/**
 * The live detection latency readout (§15.2 row 5).
 *
 * After an injection is accepted it watches the socket for the injected
 * station's first flagged verdict, and reports two latencies: wall-clock time
 * from the acknowledgement to that verdict arriving, and which faulted reading
 * it was. Then it points at the alert the verdict raised. It subscribes to the
 * live store rather than polling, so the moment is the moment the frame landed.
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import type { InferenceVerdict, Schemas } from "@/lib/api/client";
import { useAlerts } from "@/lib/api/queries";
import { formatIst } from "@/lib/format/time";
import { firstFlaggedAfter } from "@/lib/live/latency";
import { useLiveStore } from "@/lib/live/store";
import { toStationState } from "@/lib/state/severity";
import { StateDot } from "@/components/state/Figure";

type Hit = { verdict: InferenceVerdict; readingIndex: number; detectedAt: number };

export function LatencyReadout({ ack, ackAt }: { ack: Schemas["FaultInjectionAck"]; ackAt: number }) {
  const [hit, setHit] = useState<Hit | null>(null);
  const alerts = useAlerts();

  useEffect(() => {
    const unsubscribe = useLiveStore.subscribe((state) => {
      const found = firstFlaggedAfter(state.verdicts, ack.station_id, ack.starts_at);
      if (!found) return;
      setHit({ ...found, detectedAt: Date.now() });
      unsubscribe();
    });
    return unsubscribe;
  }, [ack.station_id, ack.starts_at]);

  const since = Date.parse(ack.starts_at);
  const raised = (alerts.data?.alerts ?? []).find(
    (a) => a.station_id === ack.station_id && Date.parse(a.raised_at) >= since,
  );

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
        from injection to the first flagged verdict, which came on faulted reading{" "}
        <span className="text-text">{hit.readingIndex + 1}</span>.
      </p>
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <StateDot state={toStationState(hit.verdict.anomaly.severity)} />
        {raised ? (
          <Link
            href={`/alerts/${raised.id}`}
            className="rounded-full border border-accent px-4 py-1.5 text-text hover:bg-control focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Investigate {raised.id}
          </Link>
        ) : (
          <span className="text-muted">Waiting for the alert it raised…</span>
        )}
      </div>
    </div>
  );
}
