/**
 * "Evidence by channel": the newest verdict's radar, the station's last 30
 * days of alerts, and the way into the station's full page.
 */
import Link from "next/link";
import type { AlertSummary, InferenceVerdict } from "@/lib/api/client";
import { Card } from "@/components/ui/Card";
import { EvidenceRadar } from "./EvidenceRadar";
import { FlaggedHours } from "./FlaggedHours";

type Props = {
  stationId: string;
  verdict: InferenceVerdict | null;
  alerts: { alerts: readonly AlertSummary[]; total: number } | undefined;
  until: string | null;
};

export function EvidenceCard({ stationId, verdict, alerts, until }: Props) {
  return (
    <Card label="Evidence by channel">
      <EvidenceRadar verdict={verdict} />
      <div className="mt-3">
        {alerts ? (
          <FlaggedHours alerts={alerts.alerts} total={alerts.total} until={until} />
        ) : (
          <p className="text-sm text-muted">Loading the last 30 days</p>
        )}
      </div>
      <Link
        href={`/stations/${encodeURIComponent(stationId)}`}
        className="mt-4 block rounded-[var(--sg-radius-control)] bg-selection py-2.5 text-center text-[15px] text-text hover:opacity-90"
      >
        Open station ↗
      </Link>
    </Card>
  );
}
