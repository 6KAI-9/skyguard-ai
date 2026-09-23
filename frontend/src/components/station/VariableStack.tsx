"use client";

/**
 * One station's three variables as a stack of cards (spec section 5).
 *
 * The spec adopts CardStack here and only here: one card forward at a time is
 * the right shape for three variables read one by one, and the wrong shape for
 * a list that exists to be compared. Each card carries its variable's health
 * (through `<Figure>`, so an unassessed sensor reads "never assessed"), its last
 * reading and its day as a sparkline. The stack moves on springs; the numbers on
 * the cards do not animate.
 */
import { motion, useReducedMotion } from "motion/react";
import type { Schemas } from "@/lib/api/client";
import type { Sample } from "@/lib/charts/path";
import { VARIABLE_LABEL, VARIABLE_UNIT, VARIABLES } from "@/lib/format/labels";
import { Figure } from "@/components/state/Figure";
import { Sparkline } from "@/components/charts/TimeSeries";

type Variable = Schemas["Variable"];

const BUTTON =
  "rounded-full border border-rule px-3 py-1 text-xs text-muted hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export function VariableStack({
  health,
  series,
  active,
  onChange,
}: {
  health: Partial<Record<Variable, number>>;
  series: Record<Variable, Sample[]>;
  active: number;
  onChange: (index: number) => void;
}) {
  const reducedMotion = useReducedMotion();
  const move = (step: number) => onChange((active + step + VARIABLES.length) % VARIABLES.length);

  return (
    <div
      role="group"
      aria-label="Variables"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === "ArrowRight") move(1);
        if (event.key === "ArrowLeft") move(-1);
      }}
      className="flex h-full flex-col gap-3 px-5 pb-5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <div className="relative h-56">
        {VARIABLES.map((variable, index) => {
          const depth = (index - active + VARIABLES.length) % VARIABLES.length;
          const latest = [...series[variable]].reverse().find((p) => p.v !== null)?.v ?? null;
          return (
            <motion.article
              key={variable}
              className="absolute inset-x-0 top-0 flex h-48 flex-col justify-between border border-rule bg-surface p-4"
              style={{ borderRadius: "var(--sg-radius-card)", zIndex: VARIABLES.length - depth }}
              initial={false}
              animate={{ y: depth * 14, scale: 1 - depth * 0.05, opacity: depth === 0 ? 1 : 0.55 }}
              transition={reducedMotion ? { duration: 0 } : { type: "spring", stiffness: 170, damping: 26 }}
            >
              <div className="flex items-baseline justify-between">
                <h3 data-active={depth === 0} className="text-sm font-medium text-text">
                  {VARIABLE_LABEL[variable]}
                </h3>
                <span className="text-xs text-muted">
                  health <Figure value={health[variable] ?? null} />
                </span>
              </div>
              <p className="text-4xl font-semibold tracking-tight text-text" style={{ fontVariantNumeric: "tabular-nums" }}>
                {latest === null ? (
                  <span className="text-base font-normal text-muted">no reading yet</span>
                ) : (
                  <>
                    {latest.toFixed(1)}
                    <span className="ml-1 text-base font-normal text-muted">{VARIABLE_UNIT[variable]}</span>
                  </>
                )}
              </p>
              <Sparkline points={series[variable]} label={`${VARIABLE_LABEL[variable]}, last 24 hours`} />
            </motion.article>
          );
        })}
      </div>
      <div className="flex items-center justify-between">
        <button type="button" onClick={() => move(-1)} className={BUTTON}>
          Previous variable
        </button>
        <span className="text-xs text-muted" style={{ fontVariantNumeric: "tabular-nums" }}>
          {active + 1} of {VARIABLES.length}
        </span>
        <button type="button" onClick={() => move(1)} className={BUTTON}>
          Next variable
        </button>
      </div>
    </div>
  );
}
