"use client";

/**
 * The INJECT button — the one showpiece control (spec section 4) and the one
 * place the accent fills a surface. It gives under the press, and each accepted
 * injection sends a ring out from it: weight and scale, never glow.
 */
import { AnimatePresence, motion, useReducedMotion } from "motion/react";

export function InjectButton({
  pending,
  pulseKey,
  onInject,
}: {
  pending: boolean;
  /** Changes on each accepted injection, which is what fires the ring. */
  pulseKey: string | null;
  onInject: () => void;
}) {
  const reducedMotion = useReducedMotion();
  return (
    <div className="relative inline-flex">
      <AnimatePresence>
        {pulseKey && !reducedMotion ? (
          <motion.span
            key={pulseKey}
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 rounded-full border-2 border-accent"
            initial={{ scale: 1, opacity: 0.9 }}
            animate={{ scale: 1.6, opacity: 0 }}
            transition={{ duration: 1.1, ease: "easeOut" }}
          />
        ) : null}
      </AnimatePresence>
      <motion.button
        type="button"
        disabled={pending}
        onClick={onInject}
        whileHover={reducedMotion ? undefined : { scale: 1.02 }}
        whileTap={reducedMotion ? undefined : { scale: 0.94 }}
        transition={{ type: "spring", stiffness: 400, damping: 20 }}
        className="relative rounded-full bg-accent px-10 py-4 text-lg font-semibold tracking-tight text-text hover:bg-accent-hover disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent"
      >
        {pending ? "Injecting…" : "Inject fault"}
      </motion.button>
    </div>
  );
}
