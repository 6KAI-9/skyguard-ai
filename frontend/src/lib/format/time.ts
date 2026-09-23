/**
 * Instants arrive in UTC and are shown in IST (CLAUDE.md conventions).
 *
 * Assembled from `formatToParts` rather than taken from `format`, so a runtime
 * whose locale data punctuates differently cannot change what the console
 * prints. A missing or unparseable instant is null, never "now" or the epoch.
 */
const PARTS = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

const CLOCK = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** `HH:MM` in IST, for chart axes where the date is shown once elsewhere. */
export function formatIstClock(instant: number | string): string {
  return CLOCK.format(new Date(instant));
}

export function formatIst(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const instant = new Date(iso);
  if (Number.isNaN(instant.getTime())) return null;
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    PARTS.formatToParts(instant).find((p) => p.type === type)?.value ?? "";
  // en-GB abbreviates September as "Sept"; three letters keeps the column fixed.
  return `${part("day")} ${part("month").slice(0, 3)}, ${part("hour")}:${part("minute")} IST`;
}
