/**
 * "Latest verdict": how the selected station's newest reading went through the
 * pipeline, one cell per stage (`stages`). A passing stage is lit in the normal
 * hue, a flagging one in the verdict's state hue, a skipped one hollow — and
 * every cell says its outcome in words.
 */
import type { InferenceVerdict } from "@/lib/api/client";
import { stages, type Stage } from "@/lib/format/pipeline";
import { stateColour } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

export function VerdictStrip({ stationId, verdict }: { stationId: string; verdict: InferenceVerdict | null }) {
  return (
    <section aria-label="Latest verdict" className="flex items-center gap-6 border-y border-rule px-6 py-5">
      <div className="w-36 shrink-0">
        <p className="text-[15px] text-text">Latest verdict</p>
        <p className="text-sm text-muted">{stationId} · live</p>
      </div>
      {verdict ? (
        <ol className="grid flex-1 grid-cols-6 gap-3">
          {stages(verdict).map((stage) => (
            <Cell key={stage.key} stage={stage} flagColour={stateColour(toStationState(verdict.anomaly.severity))} />
          ))}
        </ol>
      ) : (
        <p className="text-sm text-muted">Waiting for the next reading from {stationId}</p>
      )}
    </section>
  );
}

function Cell({ stage, flagColour }: { stage: Stage; flagColour: string }) {
  const colour =
    stage.status === "pass" ? "var(--sg-state-normal)" : stage.status === "flag" ? flagColour : "transparent";
  return (
    <li data-status={stage.status}>
      <div className="flex items-center gap-1.5 text-sm text-muted">
        <i
          aria-hidden="true"
          className="inline-block h-1.5 w-1.5 rounded-full"
          style={{ background: colour, border: stage.status === "skip" ? "1px solid var(--sg-muted)" : "none" }}
        />
        {stage.label}
      </div>
      <div className="mt-1 whitespace-nowrap text-[15px] text-text">{stage.result}</div>
    </li>
  );
}
