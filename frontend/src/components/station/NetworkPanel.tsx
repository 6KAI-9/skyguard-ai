"use client";

/**
 * How this station compares with the network, for one variable (ADR-0008).
 *
 * A presentation-layer view: not spatial interpolation, not a sixth evidence
 * channel, and it never fed the fusion. Below `minimum_stations` there is no
 * robust statistic worth showing, so the panel says "insufficient network
 * coverage" and lists who reported — withholding the number is not the same as
 * withholding the data.
 */
import type { Schemas } from "@/lib/api/client";
import { useNetworkConsistency } from "@/lib/api/queries";
import { VARIABLE_LABEL, VARIABLE_UNIT } from "@/lib/format/labels";
import { Failure, Loading } from "@/components/bento/ReadState";
import { Panel } from "@/components/bento/Panel";

export function NetworkPanel({ stationId, variable }: { stationId: string; variable: Schemas["Variable"] }) {
  const network = useNetworkConsistency(variable);
  const data = network.data;

  return (
    <Panel title={`Network comparison, ${VARIABLE_LABEL[variable].toLowerCase()}`} className="h-full">
      <div className="px-5 pb-5 text-sm">
        <p className="mb-3 text-xs text-muted">
          A comparison with the other stations, not evidence: it never feeds the verdict.
        </p>
        {network.isError ? (
          <Failure error={network.error} />
        ) : !data ? (
          <Loading what="network comparison" />
        ) : !data.sufficient_coverage ? (
          <>
            <p className="text-text">
              Insufficient network coverage: {data.reporting_stations} of {data.minimum_stations} stations
              needed have reported.
            </p>
            <p className="mt-3 text-xs text-muted">Reported</p>
            <ul className="mt-1 flex flex-wrap gap-2">
              {(data.deviations ?? [])
                .filter((d) => d.reported)
                .map((d) => (
                  <li
                    key={d.station_id}
                    className={`rounded-full border px-2.5 py-0.5 text-xs ${
                      d.station_id === stationId ? "border-rule-strong text-text" : "border-rule text-muted"
                    }`}
                    style={{ fontVariantNumeric: "tabular-nums" }}
                  >
                    {d.station_id}
                  </li>
                ))}
            </ul>
          </>
        ) : (
          <table className="w-full text-sm">
            <caption className="mb-2 text-left text-xs text-muted">
              Network median {format(data.network_median)} {VARIABLE_UNIT[variable]}, spread (MAD){" "}
              {format(data.network_mad)}
            </caption>
            <thead>
              <tr className="text-xs text-muted">
                <th className="py-1 text-left font-normal">Station</th>
                <th className="py-1 text-right font-normal">Value</th>
                <th className="py-1 text-right font-normal">Robust z</th>
              </tr>
            </thead>
            <tbody style={{ fontVariantNumeric: "tabular-nums" }}>
              {(data.deviations ?? []).map((d) => (
                <tr
                  key={d.station_id}
                  className={`border-t border-rule ${d.station_id === stationId ? "text-text" : "text-muted"}`}
                >
                  <td className="py-1">{d.station_id}</td>
                  <td className="py-1 text-right">{d.reported ? format(d.value) : "did not report"}</td>
                  <td className="py-1 text-right">
                    {d.robust_z === null || d.robust_z === undefined ? "—" : d.robust_z.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Panel>
  );
}

function format(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toFixed(1);
}
