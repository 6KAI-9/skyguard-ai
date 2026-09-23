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

/** The three measured variables, in the order every page shows them (ROADMAP §2). */
export const VARIABLES: readonly Schemas["Variable"][] = ["temperature", "pressure", "humidity"];

export const VARIABLE_UNIT: Record<Schemas["Variable"], string> = {
  temperature: "°C",
  pressure: "hPa",
  humidity: "%",
};
