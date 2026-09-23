/**
 * Every sensor in the network, riskiest first (§15.2 row 4, §12.3, §12.4).
 *
 * Drift is a Theil-Sen slope with its interval; time to threshold is how long
 * until the threshold *under linear continuation* — never a date, because §20.1
 * forbids predicting a failure date outright. A sensor with no drift estimate
 * has "not enough history", which is not the same as a slope of zero. Risk is
 * shown in words and weight, not in the state ramp: degradation risk is not a
 * station state, and colour means state.
 */
import type { Schemas } from "@/lib/api/client";
import type { Sample } from "@/lib/charts/path";
import { VARIABLE_LABEL, VARIABLE_UNIT, VARIABLES } from "@/lib/format/labels";
import { Figure } from "@/components/state/Figure";
import { Sparkline } from "@/components/charts/TimeSeries";

type Variable = Schemas["Variable"];
type Risk = Schemas["DegradationRisk"];

export type HealthRow = {
  stationId: string;
  variable: Variable | null;
  health: number | null;
  risk: Risk | null;
  drift: Schemas["DriftEstimate"] | null;
  trend: Sample[];
};

const RANK: Record<Risk, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 };
const RISK_LABEL: Record<Risk, string> = { HIGH: "High", MEDIUM: "Medium", LOW: "Low" };
const RISK_CLASS: Record<Risk, string> = {
  HIGH: "font-semibold text-text",
  MEDIUM: "text-text",
  LOW: "text-muted",
};
const NUM = { fontVariantNumeric: "tabular-nums" } as const;

export function buildRows(healths: readonly Schemas["StationHealth"][]): HealthRow[] {
  const rows: HealthRow[] = [];
  for (const h of healths) {
    const measured = VARIABLES.filter((v) => h.current?.[v]);
    if (measured.length === 0) {
      rows.push({ stationId: h.station_id, variable: null, health: null, risk: null, drift: null, trend: [] });
      continue;
    }
    for (const v of measured) {
      const current = h.current[v]!;
      rows.push({
        stationId: h.station_id,
        variable: v,
        health: current.health,
        risk: current.degradation_risk,
        drift: current.drift ?? null,
        trend: (h.series ?? []).map((p) => ({ t: Date.parse(p.timestamp), v: p.health_by_variable?.[v] ?? null })),
      });
    }
  }
  const rank = (row: HealthRow) => (row.risk ? RANK[row.risk] : 3);
  return rows.sort((a, b) => rank(a) - rank(b) || (a.health ?? 101) - (b.health ?? 101));
}

function thresholdText(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "not approaching the threshold";
  const span = hours < 48 ? `${Math.round(hours)} h` : `${(hours / 24).toFixed(1)} days`;
  return `about ${span} under linear continuation`;
}

export function MaintenanceTable({ healths }: { healths: readonly Schemas["StationHealth"][] }) {
  const rows = buildRows(healths);
  const recommendations = healths.filter((h) => h.maintenance_recommendation);

  return (
    <div className="grid gap-6">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-t border-rule text-xs text-muted">
            {["Station", "Sensor", "Health", "Trend", "Drift per day", "Time to threshold", "Risk"].map((h) => (
              <th key={h} scope="col" className="px-5 py-2 text-left font-normal">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.stationId}-${row.variable ?? "none"}`} className="border-t border-rule">
              <th scope="row" className="px-5 py-2.5 text-left font-medium text-text" style={NUM}>
                {row.stationId}
              </th>
              {row.variable === null ? (
                <td colSpan={6} className="px-5 py-2.5 text-muted">
                  never assessed
                </td>
              ) : (
                <>
                  <td className="px-5 py-2.5 text-text">{VARIABLE_LABEL[row.variable]}</td>
                  <td className="px-5 py-2.5">
                    <Figure value={row.health} />
                  </td>
                  <td className="w-32 px-5 py-2.5">
                    <Sparkline points={row.trend} label={`${row.stationId} ${VARIABLE_LABEL[row.variable]} health trend`} />
                  </td>
                  <td className="px-5 py-2.5 text-text" style={NUM}>
                    {row.drift ? (
                      <>
                        {row.drift.slope_per_day >= 0 ? "+" : ""}
                        {row.drift.slope_per_day.toFixed(2)} {VARIABLE_UNIT[row.variable]}{" "}
                        <span className="text-muted">
                          ({row.drift.confidence_interval[0].toFixed(1)} to {row.drift.confidence_interval[1].toFixed(1)})
                        </span>
                      </>
                    ) : (
                      <span className="text-muted">not enough history</span>
                    )}
                  </td>
                  <td className="px-5 py-2.5 text-muted">
                    {row.drift ? thresholdText(row.drift.time_to_threshold_hours) : "—"}
                  </td>
                  <td className={`px-5 py-2.5 ${row.risk ? RISK_CLASS[row.risk] : "text-muted"}`}>
                    {row.risk ? RISK_LABEL[row.risk] : "—"}
                  </td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>

      {recommendations.length > 0 ? (
        <section className="px-5 pb-5">
          <h3 className="text-sm font-medium text-text">Maintenance recommendations</h3>
          <ul className="mt-2 grid gap-1.5 text-sm">
            {recommendations.map((h) => (
              <li key={h.station_id} className="grid grid-cols-[6rem_1fr] gap-4">
                <span className="text-muted" style={NUM}>
                  {h.station_id}
                </span>
                <span className="text-text">{h.maintenance_recommendation}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
