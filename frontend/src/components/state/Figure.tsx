/**
 * The null rule, enforced in one place.
 *
 * ADR-0060: a station nothing has assessed has null status, health and trust,
 * and must not be answered with a default. Nothing else in this application
 * formats a figure, so "null renders as never assessed" is structural rather
 * than a convention every page has to remember.
 */
export type StationState = "normal" | "watch" | "suspicious" | "critical";

const STATE_TOKEN: Record<StationState, string> = {
  normal: "var(--sg-state-normal)",
  watch: "var(--sg-state-watch)",
  suspicious: "var(--sg-state-suspicious)",
  critical: "var(--sg-state-critical)",
};

export function Figure({ value, unit }: { value: number | null; unit?: string }) {
  if (value === null || value === undefined) {
    return (
      <span
        role="status"
        data-assessed="false"
        style={{ color: "var(--sg-muted)", fontVariantNumeric: "tabular-nums" }}
      >
        never assessed
      </span>
    );
  }
  return (
    <span role="status" data-assessed="true" style={{ fontVariantNumeric: "tabular-nums" }}>
      {value}
      {unit ? <span style={{ color: "var(--sg-muted)" }}> {unit}</span> : null}
    </span>
  );
}

/**
 * State as colour AND text. Section 15.4 requires a colour-blind-safe treatment
 * because the whole interface encodes status in colour; the label is the second
 * channel, and it is not optional.
 */
export function StateDot({ state }: { state: StationState | null }) {
  const colour = state ? STATE_TOKEN[state] : "var(--sg-state-unknown)";
  const label = state ?? "never assessed";
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <span
        aria-hidden="true"
        style={{
          width: 8,
          height: 8,
          borderRadius: 9999,
          background: colour,
          boxSizing: "border-box",
          // An unassessed station is hollow as well as grey: shape is the
          // second channel, so it survives a monochrome projector.
          border: state ? "none" : "1px solid var(--sg-rule-strong)",
        }}
      />
      <span style={{ color: "var(--sg-muted)", fontSize: 11 }}>{label}</span>
    </span>
  );
}
