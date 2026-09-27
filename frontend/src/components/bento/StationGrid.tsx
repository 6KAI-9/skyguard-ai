/**
 * Every station, one row each, full width beneath the map (layout C).
 *
 * The grid stays calm (spec section 4): no row animates, and a value lands at
 * what the backend says. Health and trust go through `<Figure>`, so a station
 * nothing has assessed reads "never assessed" rather than 0 or 100 (ADR-0060).
 */
import Link from "next/link";
import type { StationSummary } from "@/lib/api/client";
import { formatIst } from "@/lib/format/time";
import { toStationState } from "@/lib/state/severity";
import { Figure, StateDot } from "@/components/state/Figure";

const HEAD = ["Station", "Name", "State", "Health", "Trust", "Last report"];

/**
 * A figure with a hairline 0-100 bar beside it, so a 73 among 98s is visible
 * from three metres. Neutral ink, deliberately: colour is reserved for state
 * (section 15.4), and a bar that turned amber below some cut-off would invent a
 * threshold the engine never set. No value, no bar — an empty track reads as 0.
 */
function Measured({ value, label }: { value: number | null; label: string }) {
  return (
    <span className="inline-flex items-center gap-3">
      <span className="w-7 text-right">
        <Figure value={value} />
      </span>
      {value === null ? null : (
        <span
          role="meter"
          aria-label={label}
          aria-valuenow={value}
          aria-valuemin={0}
          aria-valuemax={100}
          className="relative block h-1 w-20 overflow-hidden rounded-full bg-rule"
        >
          <span
            className="absolute inset-y-0 left-0 rounded-full bg-muted"
            style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
          />
        </span>
      )}
    </span>
  );
}

export function StationGrid({ stations }: { stations: readonly StationSummary[] }) {
  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr className="border-t border-rule">
          {HEAD.map((label) => (
            <th key={label} scope="col" className="px-5 py-2 text-left text-xs font-normal text-muted">
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {stations.map((station) => (
          <tr key={station.id} className="border-t border-rule hover:bg-canvas">
            <th scope="row" className="px-5 py-2.5 text-left font-medium">
              <Link
                href={`/stations/${station.id}`}
                className="text-text hover:text-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                style={{ fontVariantNumeric: "tabular-nums" }}
              >
                {station.id}
              </Link>
            </th>
            <td className="px-5 py-2.5 text-text">{station.name}</td>
            <td className="px-5 py-2.5">
              <StateDot state={toStationState(station.status)} />
            </td>
            <td className="px-5 py-2.5">
              <Measured value={station.health ?? null} label={`${station.id} health`} />
            </td>
            <td className="px-5 py-2.5">
              <Measured value={station.trust ?? null} label={`${station.id} trust`} />
            </td>
            <td className="px-5 py-2.5 text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
              {formatIst(station.last_reported_at) ?? "never reported"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
