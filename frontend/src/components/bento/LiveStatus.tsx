"use client";

/**
 * Whether the stream is live, and whether it has dropped anything.
 *
 * A sequence gap is the server saying this client fell behind (ADR-0063), so
 * it is shown and counted rather than smoothed over (spec section 6). The dot is
 * filled when live and hollow when not — shape carries the state, and colour
 * stays reserved for stations.
 */
import { useLiveStore } from "@/lib/live/store";

export function LiveStatus() {
  const connected = useLiveStore((s) => s.connected);

  return (
    <span className="inline-flex items-center gap-3 text-xs" role="status">
      <span className="inline-flex items-center gap-2">
        <span
          aria-hidden="true"
          className="inline-block h-2 w-2 rounded-full"
          style={
            connected
              ? { background: "var(--sg-text)" }
              : { border: "1px solid var(--sg-muted)", background: "transparent" }
          }
        />
        <span className={connected ? "text-text" : "text-muted"}>
          {connected ? "Live" : "Reconnecting…"}
        </span>
      </span>
      <StreamGap />
    </span>
  );
}

/** The dropped-frame count alone, for a header that states liveness in its own words. */
export function StreamGap() {
  const gaps = useLiveStore((s) => s.gaps);
  return gaps > 0 ? (
    <span
      className="text-xs text-muted"
      title="The server dropped frames because this page fell behind. Nothing was interpolated."
      style={{ fontVariantNumeric: "tabular-nums" }}
    >
      Stream gap ×{gaps}
    </span>
  ) : null;
}
