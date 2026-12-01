/**
 * Typed fixtures for the Command Centre's tests.
 *
 * Full contract shapes, not `as never` fragments: a component that reads a
 * field the fixture leaves out would otherwise pass on `undefined`. Values are
 * plausible readings for one station, chosen by hand; no test asserts them
 * except against what the test itself put in.
 */
import type { AlertSummary, InferenceVerdict, StationSummary } from "@/lib/api/client";

type Patch<T> = { [K in keyof T]?: T[K] extends object ? Patch<T[K]> | T[K] : T[K] };

export function station(over: Partial<StationSummary> = {}): StationSummary {
  return {
    id: "AWS-001",
    name: "New Delhi / Palam",
    latitude: 28.56,
    longitude: 77.11,
    elevation_m: 233,
    climate_zone: null,
    status: "NORMAL",
    health: 90,
    trust: 85,
    last_reported_at: "2024-02-17T09:00:00Z",
    ...over,
  };
}

export function verdict(over: Patch<InferenceVerdict> = {}): InferenceVerdict {
  const base: InferenceVerdict = {
    station_id: "AWS-001",
    timestamp: "2024-02-17T09:00:00Z",
    observed: { temperature: 22, pressure: 1010, humidity: 41 },
    derived: { dew_point: 8.3, vapour_pressure: 10.9, saturation_vapour_pressure: 26.4 },
    qc_flags: { temperature: 0, pressure: 0, humidity: 0 },
    anomaly: {
      score: 0.12,
      flagged: false,
      severity: "NORMAL",
      detection_confidence: 0.9,
      calibrated_probability: null,
      evidence: { statistical: 0.1, isolation: 0.2, temporal: 0.15, coherence: 0.05, persistence: 0.02, reanalysis: 0 },
      extreme_guard: { G: 0, reasons: [], verdict: "INDETERMINATE" },
    },
    root_cause: { type: "UNKNOWN", faulty_variable: null, confidence: 0 },
    explanation: {
      narrative: "All channels agree the reading is ordinary.",
      contributions: [
        { channel: "statistical", weight: 0.2 },
        { channel: "isolation", weight: 0.2 },
        { channel: "temporal", weight: 0.2 },
        { channel: "coherence", weight: 0.2 },
        { channel: "persistence", weight: 0.2 },
      ],
    },
    correction: { applied: false, value: null, prediction_interval: null, confidence: null, method: null, model_version: null },
    trust_score: { observation: 90, station: 85 },
  };
  return merge(base, over) as InferenceVerdict;
}

export function alert(over: Partial<AlertSummary> = {}): AlertSummary {
  return {
    id: "ALERT-0001",
    station_id: "AWS-004",
    raised_at: "2024-02-17T09:00:00Z",
    closed_at: null,
    severity: "CRITICAL",
    root_cause: "SPIKE",
    faulty_variable: "temperature",
    anomaly_score: 0.94,
    acknowledged: false,
    human_decision: null,
    ...over,
  };
}

function merge(base: unknown, over: unknown): unknown {
  if (Array.isArray(over) || over === null || typeof over !== "object") return over;
  const out: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const [key, value] of Object.entries(over)) {
    out[key] = value === undefined ? out[key] : merge(out[key], value);
  }
  return out;
}
