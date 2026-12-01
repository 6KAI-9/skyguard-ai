/**
 * The card a map station shows on hover or focus: its latest reading, health,
 * trust and when it last reported. A value the stream has not delivered is a
 * dash; a health or trust nothing has assessed says so (ADR-0060).
 */
import type { InferenceVerdict, StationSummary } from "@/lib/api/client";
import { Figure } from "@/components/state/Figure";
import { formatIst } from "@/lib/format/time";
import { stateColour, stateWord, titleCase } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

const reading = (value: number | null | undefined, digits: number, unit: string) =>
  value === null || value === undefined ? "—" : `${value.toFixed(digits)} ${unit}`;

export function StationCard({ station, verdict }: { station: StationSummary; verdict: InferenceVerdict | null }) {
  const state = toStationState(station.status);
  const observed = verdict?.observed;
  return (
    <div
      role="tooltip"
      className="pointer-events-none w-56 rounded-xl border border-rule bg-surface p-3 text-xs shadow-lg"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="font-medium text-text">
          {station.id} · {station.name.split(" / ")[0]}
        </span>
        <span style={{ color: stateColour(state) }}>{titleCase(stateWord(state))}</span>
      </div>
      <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-muted">
        <dt>Temperature</dt>
        <dd className="text-right text-text tabular-nums">{reading(observed?.temperature, 1, "°C")}</dd>
        <dt>Pressure</dt>
        <dd className="text-right text-text tabular-nums">{reading(observed?.pressure, 1, "hPa")}</dd>
        <dt>Humidity</dt>
        <dd className="text-right text-text tabular-nums">{reading(observed?.humidity, 0, "%")}</dd>
        <dt>Health</dt>
        <dd className="text-right text-text">
          <Figure value={station.health ?? null} />
        </dd>
        <dt>Trust</dt>
        <dd className="text-right text-text">
          <Figure value={station.trust ?? null} />
        </dd>
      </dl>
      <p className="mt-2 text-muted">
        {station.last_reported_at ? `Last reading ${formatIst(station.last_reported_at)}` : "No reading yet"}
      </p>
    </div>
  );
}
