/**
 * The contract's enums, in the words an operator reads.
 *
 * `MULTIVARIATE_INCONSISTENCY` is how the engine names it; "cross-variable
 * inconsistency" is what a meteorologist would call the same thing. One table,
 * so the alert stream, the investigation page and FaultLab say it alike.
 */
import type { Schemas } from "@/lib/api/client";

export const ROOT_CAUSE_LABEL: Record<Schemas["RootCauseType"], string> = {
  SPIKE: "Spike",
  DROP: "Drop",
  FROZEN: "Frozen value",
  DRIFT: "Drift",
  NOISE: "Noise",
  MISSING: "Missing data",
  COMMUNICATION: "Communication loss",
  CALIBRATION_OFFSET: "Calibration offset",
  MULTIVARIATE_INCONSISTENCY: "Cross-variable inconsistency",
  UNKNOWN: "Unknown cause",
};

export const VARIABLE_LABEL: Record<Schemas["Variable"], string> = {
  temperature: "Temperature",
  pressure: "Pressure",
  humidity: "Humidity",
};

export const FAULT_LABEL: Record<Schemas["FaultType"], string> = {
  SPIKE: "Spike",
  DROP: "Drop",
  FROZEN: "Frozen value",
  DRIFT: "Drift",
  NOISE: "Noise",
  MISSING: "Missing data",
  COMMUNICATION: "Communication loss",
  MULTIVARIATE: "Cross-variable inconsistency",
  CALIBRATION_OFFSET: "Calibration offset",
};

export const BAND_LABEL: Record<Schemas["SeverityBand"], string> = {
  mild: "Mild",
  moderate: "Moderate",
  severe: "Severe",
  gross: "Gross",
};

export const CHANNEL_LABEL: Record<Schemas["EvidenceChannel"], string> = {
  statistical: "Statistical",
  isolation: "Isolation forest",
  temporal: "Temporal model",
  coherence: "Thermodynamic coherence",
  persistence: "Persistence",
  reanalysis: "ERA5 reanalysis",
};

export const DECISION_LABEL: Record<Schemas["HumanDecision"], string> = {
  confirmed: "sensor fault confirmed",
  false_alarm: "false alarm",
  genuine: "genuine weather",
};

export const GUARD_LABEL: Record<Schemas["GuardVerdict"], string> = {
  SENSOR_FAULT: "Sensor fault",
  GENUINE_EXTREME: "Genuine extreme weather",
  INDETERMINATE: "Undecided",
};

/** Probabilities and weights as whole percentages. */
export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${Math.round(value * 100)}%`;
}

/** The three measured variables, in the order every page shows them (ROADMAP §2). */
export const VARIABLES: readonly Schemas["Variable"][] = ["temperature", "pressure", "humidity"];

export const VARIABLE_UNIT: Record<Schemas["Variable"], string> = {
  temperature: "°C",
  pressure: "hPa",
  humidity: "%",
};

/** The three variables as a meteorologist abbreviates them in a tight cell. */
export const VARIABLE_SHORT: Record<Schemas["Variable"], string> = {
  temperature: "T",
  pressure: "P",
  humidity: "RH",
};

/** Channel names short enough for a radar axis or a strip cell. */
export const CHANNEL_SHORT: Record<Schemas["EvidenceChannel"], string> = {
  statistical: "Statistical",
  isolation: "Isolation",
  temporal: "Temporal",
  coherence: "Coherence",
  persistence: "Persistence",
  reanalysis: "ERA5",
};

/** Layer-0 QC codes (backend `QCFlag`) in words. */
export const QC_LABEL: Record<Schemas["QCFlag"], string> = {
  0: "good",
  1: "inconsistent",
  2: "doubtful",
  3: "erroneous",
  9: "missing",
};
