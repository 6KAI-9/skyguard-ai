/**
 * How one verdict was reached, as the six cells of the Command Centre's
 * "Latest verdict" strip: QC, Channels, Fusion, Guard, Cause, Fix.
 *
 * Each cell passes, flags or skips, with a result short enough for its cell.
 * The channel named is the strongest of the channels shown (`shownChannels`),
 * so a silent ERA5 channel is never named (ADR-0089); a fix is drawn only when
 * the correction was applied (ADR-0092 review focus).
 */
import type { InferenceVerdict } from "@/lib/api/client";
import { shownChannels } from "./channels";
import { CHANNEL_SHORT, QC_LABEL, ROOT_CAUSE_LABEL, VARIABLE_SHORT, VARIABLE_UNIT, VARIABLES } from "./labels";

export type StageKey = "qc" | "channels" | "fusion" | "guard" | "cause" | "fix";
export type Stage = { key: StageKey; label: string; status: "pass" | "flag" | "skip"; result: string };

const NONE = "None";

function qc(v: InferenceVerdict): Stage {
  const failed = VARIABLES.find((variable) => v.qc_flags[variable] !== 0);
  return failed
    ? { key: "qc", label: "QC", status: "flag", result: `${VARIABLE_SHORT[failed]} ${QC_LABEL[v.qc_flags[failed]]}` }
    : { key: "qc", label: "QC", status: "pass", result: "Passed" };
}

function channels(v: InferenceVerdict): Stage {
  const shown = shownChannels(v.explanation.contributions);
  const strongest = shown.reduce((best, c) =>
    (v.anomaly.evidence[c] ?? 0) > (v.anomaly.evidence[best] ?? 0) ? c : best,
  );
  return { key: "channels", label: "Channels", status: v.anomaly.flagged ? "flag" : "pass", result: CHANNEL_SHORT[strongest] };
}

function guard(v: InferenceVerdict): Stage {
  const verdict = v.anomaly.extreme_guard.verdict;
  if (verdict === "GENUINE_EXTREME") return { key: "guard", label: "Guard", status: "pass", result: "Genuine extreme" };
  if (verdict === "SENSOR_FAULT") return { key: "guard", label: "Guard", status: "flag", result: "Sensor fault" };
  return { key: "guard", label: "Guard", status: "skip", result: "Undecided" };
}

function cause(v: InferenceVerdict): Stage {
  if (!v.anomaly.flagged) return { key: "cause", label: "Cause", status: "skip", result: NONE };
  const { type, faulty_variable } = v.root_cause;
  const label = ROOT_CAUSE_LABEL[type];
  const result = faulty_variable ? `${VARIABLE_SHORT[faulty_variable]} ${label.toLowerCase()}` : label;
  return { key: "cause", label: "Cause", status: "flag", result };
}

function fix(v: InferenceVerdict): Stage {
  const { applied, value } = v.correction;
  if (!applied || value === null || value === undefined) return { key: "fix", label: "Fix", status: "skip", result: NONE };
  const variable = v.root_cause.faulty_variable;
  const unit = variable ? ` ${VARIABLE_UNIT[variable]}` : "";
  return { key: "fix", label: "Fix", status: "flag", result: `${value.toFixed(1)}${unit}` };
}

export function stages(v: InferenceVerdict): Stage[] {
  const score = v.anomaly.score.toFixed(2);
  const fusion: Stage = { key: "fusion", label: "Fusion", status: v.anomaly.flagged ? "flag" : "pass", result: `Score ${score}` };
  return [qc(v), channels(v), fusion, guard(v), cause(v), fix(v)];
}
