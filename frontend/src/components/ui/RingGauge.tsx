"use client";

/**
 * A 0–100 figure as a ring: the arc sweeps to the value, then the number
 * appears at its real value — never counted up through values nobody measured
 * (ADR-0092 rule 6). The meter states the value to assistive tech from the
 * first paint; under reduced motion the figure is there at once. Null is
 * "never assessed": no arc, no meter (ADR-0060).
 */
import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";

export const SWEEP_MS = 650;
const R = 15;
const C = 2 * Math.PI * R;

export function RingGauge({ label, value, suffix = "" }: { label: string; value: number | null; suffix?: string }) {
  const reduced = useReducedMotion() ?? false;
  const [swept, setSwept] = useState(reduced);
  useEffect(() => {
    if (reduced || value === null) return;
    const timer = setTimeout(() => setSwept(true), SWEEP_MS);
    return () => clearTimeout(timer);
  }, [reduced, value]);

  if (value === null) {
    return (
      <div className="flex items-center gap-3">
        <svg width={40} height={40} aria-hidden="true">
          <circle cx={20} cy={20} r={R} fill="none" stroke="var(--sg-state-unknown)" strokeDasharray="2 3" />
        </svg>
        <div>
          <div className="text-sm text-muted">{label}</div>
          <div className="text-sm text-muted">never assessed</div>
        </div>
      </div>
    );
  }
  const shown = reduced || swept;
  const fraction = Math.min(Math.max(value, 0), 100) / 100;
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      className="flex items-center gap-3"
    >
      <svg width={40} height={40} aria-hidden="true" style={{ transform: "rotate(-90deg)" }}>
        <circle cx={20} cy={20} r={R} fill="none" stroke="var(--sg-control)" strokeWidth={2} />
        <circle
          cx={20}
          cy={20}
          r={R}
          fill="none"
          stroke="var(--sg-accent)"
          strokeWidth={2}
          strokeLinecap="round"
          strokeDasharray={C}
          strokeDashoffset={reduced ? C * (1 - fraction) : undefined}
          style={reduced ? undefined : { strokeDashoffset: C * (1 - fraction), transition: `stroke-dashoffset ${SWEEP_MS}ms ease-out` }}
        />
      </svg>
      <div>
        <div className="text-sm text-muted">{label}</div>
        <div className="text-[15px] font-medium text-text tabular-nums">{shown ? `${value}${suffix}` : " "}</div>
      </div>
    </div>
  );
}
