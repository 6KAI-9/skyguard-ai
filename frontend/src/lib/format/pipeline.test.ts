import { describe, expect, it } from "vitest";
import { verdict } from "@/lib/testing/fixtures";
import { stages } from "./pipeline";

const byKey = (v: Parameters<typeof stages>[0]) => Object.fromEntries(stages(v).map((s) => [s.key, s]));

const spike = verdict({
  station_id: "AWS-004",
  observed: { temperature: 32.2 },
  anomaly: {
    score: 0.94,
    flagged: true,
    severity: "CRITICAL",
    evidence: { statistical: 0.97, isolation: 0.74, temporal: 0.82, coherence: 0.88, persistence: 0.31, reanalysis: 0 },
    extreme_guard: { G: 0.1, reasons: [], verdict: "SENSOR_FAULT" },
  },
  root_cause: { type: "SPIKE", faulty_variable: "temperature", confidence: 0.9 },
  correction: { applied: true, value: 19.6, prediction_interval: [18.9, 20.4] },
});

describe("stages", () => {
  it("names the six stages in pipeline order", () => {
    expect(stages(spike).map((s) => s.key)).toEqual(["qc", "channels", "fusion", "guard", "cause", "fix"]);
  });

  it("reads a flagged spike the way the design shows it", () => {
    const s = byKey(spike);
    expect(s.qc).toMatchObject({ status: "pass", result: "Passed" });
    expect(s.channels).toMatchObject({ status: "flag", result: "Statistical" });
    expect(s.fusion).toMatchObject({ status: "flag", result: "Score 0.94" });
    expect(s.guard).toMatchObject({ status: "flag", result: "Sensor fault" });
    expect(s.cause).toMatchObject({ status: "flag", result: "T spike" });
    expect(s.fix).toMatchObject({ status: "flag", result: "19.6 °C" });
  });

  it("passes an ordinary reading and skips what had nothing to do", () => {
    const s = byKey(verdict());
    expect(s.fusion).toMatchObject({ status: "pass", result: "Score 0.12" });
    expect(s.cause).toMatchObject({ status: "skip", result: "None" });
    expect(s.fix).toMatchObject({ status: "skip", result: "None" });
  });

  it("flags QC on the variable that failed it, in words", () => {
    const s = byKey(verdict({ qc_flags: { temperature: 0, pressure: 9, humidity: 0 } }));
    expect(s.qc).toMatchObject({ status: "flag", result: "P missing" });
  });

  it("keeps a genuine extreme as a pass, not a fault", () => {
    const s = byKey(verdict({ anomaly: { extreme_guard: { G: 0.9, reasons: [], verdict: "GENUINE_EXTREME" } } }));
    expect(s.guard).toMatchObject({ status: "pass", result: "Genuine extreme" });
  });

  it("never names ERA5 as the strongest channel when it did not take part", () => {
    const v = verdict({ anomaly: { evidence: { statistical: 0.1, isolation: 0.1, temporal: 0.1, coherence: 0.2, persistence: 0.1, reanalysis: 0.99 } } });
    expect(byKey(v).channels.result).toBe("Coherence");
  });

  it("does not draw a fix that was not applied, even with a value present", () => {
    const v = verdict({ correction: { applied: false, value: 19.6 } });
    expect(byKey(v).fix).toMatchObject({ status: "skip", result: "None" });
  });
});
