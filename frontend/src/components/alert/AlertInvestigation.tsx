"use client";

/**
 * Alert Investigation (ROADMAP §15.2 row 3): why the system raised this alert,
 * what it believes happened, what it would put in the reading's place — and
 * the human's answer.
 *
 * Reading order follows an operator's questions: what is it (narrative, root
 * cause, faulty variable), how sure (score, calibrated probability, detection
 * confidence), why (channel contributions and evidence), is it weather (the
 * extreme-event guard), what now (the correction and the decision).
 */
import Link from "next/link";
import { useAlert } from "@/lib/api/queries";
import { shownChannels } from "@/lib/format/channels";
import { CHANNEL_LABEL, GUARD_LABEL, percent, ROOT_CAUSE_LABEL, VARIABLE_LABEL } from "@/lib/format/labels";
import { formatIst } from "@/lib/format/time";
import { toStationState } from "@/lib/state/severity";
import { PageShell } from "@/components/PageShell";
import { Panel } from "@/components/bento/Panel";
import { Failure, Loading } from "@/components/bento/ReadState";
import { StateDot } from "@/components/state/Figure";
import { ContributionBars } from "./ContributionBars";
import { CorrectionDiff } from "./CorrectionDiff";
import { FeedbackControls } from "./FeedbackControls";

const NUM = { fontVariantNumeric: "tabular-nums" } as const;

export function AlertInvestigation({ id }: { id: string }) {
  const detail = useAlert(id);

  if (detail.isError || !detail.data) {
    return (
      <PageShell current={null}>
        <main className="min-h-0 flex-1 overflow-y-auto p-6">
          <Panel title={`Alert ${id}`}>
            {detail.isError ? <Failure error={detail.error} /> : <Loading what="alert" />}
          </Panel>
        </main>
      </PageShell>
    );
  }

  const { alert, verdict } = detail.data;
  const { anomaly, root_cause, explanation, correction, trust_score } = verdict;
  const variable = root_cause.faulty_variable ?? null;
  const probability = anomaly.calibrated_probability;

  const figures: [string, string][] = [
    ["Anomaly score", anomaly.score.toFixed(3)],
    ["Probability of a fault", probability === null || probability === undefined ? "uncalibrated" : percent(probability)],
    ["Detection confidence", percent(anomaly.detection_confidence)],
    ["Trust in this reading", `${trust_score.observation}`],
    ["Trust in the station", `${trust_score.station}`],
  ];
  const reasons = anomaly.extreme_guard.reasons ?? [];

  return (
    <PageShell current={null}>
      <main className="min-h-0 flex-1 overflow-y-auto grid gap-6 p-6 lg:grid-cols-12">
        <section
          className="flex flex-wrap items-end justify-between gap-6 border border-rule bg-surface px-6 py-5 lg:col-span-12"
          style={{ borderRadius: "var(--sg-radius-card)" }}
        >
          <div>
            <h1 className="text-3xl font-semibold tracking-tight text-text">
              {ROOT_CAUSE_LABEL[root_cause.type]}
              {variable ? (
                <span className="font-normal text-muted"> in {VARIABLE_LABEL[variable].toLowerCase()}</span>
              ) : null}
            </h1>
            <p className="mt-1 text-sm text-muted" style={NUM}>
              {alert.id} at{" "}
              <Link href={`/stations/${alert.station_id}`} className="text-text hover:text-accent-hover">
                {alert.station_id}
              </Link>
              , raised {formatIst(alert.raised_at)}
              {alert.closed_at ? `, closed ${formatIst(alert.closed_at)}` : ", still open"}
            </p>
          </div>
          <div className="flex items-center gap-6 text-sm">
            <StateDot state={toStationState(alert.severity)} />
            <span className="text-muted">
              root cause confidence{" "}
              <span className="text-text" style={NUM}>
                {percent(root_cause.confidence)}
              </span>
            </span>
          </div>
        </section>

        <div className="lg:col-span-7">
          <Panel title="What happened" className="h-full">
            <p className="px-5 pb-5 text-lg leading-relaxed text-text" style={{ maxWidth: "70ch" }}>
              {explanation.narrative}
            </p>
          </Panel>
        </div>
        <div className="lg:col-span-5">
          <Panel title="How sure" className="h-full">
            <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-2 px-5 pb-5 text-sm">
              {figures.map(([term, value]) => (
                <div key={term} className="contents">
                  <dt className="text-muted">{term}</dt>
                  <dd className="text-right text-text" style={NUM}>
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </Panel>
        </div>

        <div className="lg:col-span-6">
          <Panel title="Why: each channel's share of the verdict" className="h-full">
            <div className="px-5 pb-5">
              <ContributionBars contributions={explanation.contributions ?? []} />
            </div>
          </Panel>
        </div>
        <div className="lg:col-span-6">
          <Panel title="Evidence each channel saw" className="h-full">
            <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-2 px-5 pb-5 text-sm">
              {shownChannels(explanation.contributions).map((channel) => (
                <div key={channel} className="contents">
                  <dt className="text-muted">{CHANNEL_LABEL[channel]}</dt>
                  <dd className="text-right text-text" style={NUM}>
                    {anomaly.evidence[channel].toFixed(2)}
                  </dd>
                </div>
              ))}
            </dl>
          </Panel>
        </div>

        <div className="lg:col-span-7">
          <Panel title="Raw against corrected" className="h-full">
            <div className="px-5 pb-5">
              <CorrectionDiff variable={variable} observed={verdict.observed} correction={correction} />
            </div>
          </Panel>
        </div>
        <div className="lg:col-span-5">
          <Panel title="Could this be real weather?" className="h-full">
            <div className="px-5 pb-5 text-sm">
              <p className="text-lg font-medium text-text">{GUARD_LABEL[anomaly.extreme_guard.verdict]}</p>
              <p className="mt-1 text-xs text-muted" style={NUM}>
                Extreme-event guard G = {anomaly.extreme_guard.G.toFixed(2)}
              </p>
              {reasons.length > 0 ? (
                <ul className="mt-3 grid gap-1 text-text">
                  {reasons.map((reason) => (
                    <li key={reason}>{sentence(reason)}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          </Panel>
        </div>

        <div className="lg:col-span-12">
          <Panel title="Your decision">
            <div className="px-5 pb-5">
              <FeedbackControls alertId={alert.id} recorded={alert.human_decision} />
            </div>
          </Panel>
        </div>
      </main>
    </PageShell>
  );
}

/** `vapour_pressure_discontinuity` → "Vapour pressure discontinuity". */
function sentence(code: string): string {
  const words = code.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
