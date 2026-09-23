/**
 * The station's digital-twin profile: what the models learned about how this
 * station normally behaves. Every field is nullable in the contract, and a
 * profile never trained is said to be untrained, not shown as zeros.
 */
import type { Schemas } from "@/lib/api/client";
import { VARIABLE_LABEL, VARIABLE_UNIT, VARIABLES } from "@/lib/format/labels";
import { formatIst } from "@/lib/format/time";

export function TwinProfile({ profile }: { profile: Schemas["DigitalTwinProfile"] }) {
  if (!profile.trained_at) {
    return <p className="px-5 pb-5 text-sm text-muted">No profile has been trained for this station yet.</p>;
  }
  const rows: [string, string][] = [
    ["Trained", formatIst(profile.trained_at) ?? "—"],
    ["Readings used", profile.observations_used?.toLocaleString("en-IN") ?? "—"],
    [
      "Diurnal swing",
      profile.diurnal_amplitude_c === null || profile.diurnal_amplitude_c === undefined
        ? "—"
        : `${profile.diurnal_amplitude_c.toFixed(1)} °C`,
    ],
    ...VARIABLES.map((v): [string, string] => {
      const scale = profile.residual_scale?.[v];
      return [
        `${VARIABLE_LABEL[v]} typical error`,
        scale === undefined || scale === null ? "—" : `${scale.toFixed(2)} ${VARIABLE_UNIT[v]}`,
      ];
    }),
  ];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 px-5 pb-5 text-sm">
      {rows.map(([term, value]) => (
        <div key={term} className="contents">
          <dt className="text-muted">{term}</dt>
          <dd className="text-right text-text" style={{ fontVariantNumeric: "tabular-nums" }}>
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
